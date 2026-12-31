"""Independent fresh-pulse sweeps, keeping only small per-point result records."""
import copy
import queue
import signal
import time

import numpy as np

from .beam_test import BeamTest, blocks, cavity_sample_position, cavity_sample_direction
from .config import Configuration


class CarrierHistory:
    """Stream every fine-step probe into bounded extrema-preserving time bins."""
    def __init__(self, solver, steps, x_um):
        self.dt = solver.config.dt_ps
        self.steps = steps
        self.stride = max(1,(steps+399)//400)
        count = (steps+self.stride-1)//self.stride
        ix = int(np.argmin(abs(solver.x_um-x_um)))
        # Reuse the existing native/Python per-step point-probe channel.
        solver.probe_indices[0] = ix
        self.z = solver.probe_indices[4:6].copy()  # gain center, absorber center
        self.z_mm = solver.z_mm[self.z].copy()
        self.x_um = float(solver.x_um[ix])
        self.requested_x_um = x_um
        self.initial = solver.carriers[self.z,ix].copy()
        self.last = self.initial.copy()
        self.minimum = np.full((count,2),np.inf)
        self.maximum = np.full((count,2),-np.inf)
        self.min_step = np.zeros((count,2),dtype=np.int64)
        self.max_step = np.zeros((count,2),dtype=np.int64)
        self.recorded = 0

    def collect(self, solver, start):
        indices = np.arange(start,solver.step_number)
        values = solver.probe_traces[indices % len(solver.probe_traces),0,1:3]
        bins = indices//self.stride
        for bucket in np.unique(bins):
            selected = np.flatnonzero(bins==bucket)
            for channel in range(2):
                lo = selected[np.argmin(values[selected,channel])]
                hi = selected[np.argmax(values[selected,channel])]
                if values[lo,channel] < self.minimum[bucket,channel]:
                    self.minimum[bucket,channel] = values[lo,channel]
                    self.min_step[bucket,channel] = indices[lo]+1
                if values[hi,channel] > self.maximum[bucket,channel]:
                    self.maximum[bucket,channel] = values[hi,channel]
                    self.max_step[bucket,channel] = indices[hi]+1
        if len(values):
            self.last = values[-1].copy()
            self.recorded += len(values)

    def snapshot(self):
        result = {'requested_x_um':self.requested_x_um,'actual_x_um':self.x_um,
                  'dt_ps':self.dt,'samples':self.recorded+1}
        for channel,name in enumerate(('gain','absorber')):
            points = {0:float(self.initial[channel]),self.recorded:float(self.last[channel])}
            for bucket in range(len(self.minimum)):
                if np.isfinite(self.minimum[bucket,channel]):
                    points[int(self.min_step[bucket,channel])] = float(self.minimum[bucket,channel])
                    points[int(self.max_step[bucket,channel])] = float(self.maximum[bucket,channel])
            chosen = sorted(points)
            result[name] = {'x':[i*self.dt for i in chosen],
                            'y':[points[i] for i in chosen],'z_mm':float(self.z_mm[channel])}
        return result


def pulse_fwhm_ps(line, dt):
    """Nearest half-maximum crossings around the strongest peak on a ring."""
    line = np.asarray(line)
    if len(line)<2 or not np.isfinite(line).all():
        return None
    peak = int(np.argmax(line))
    half = float(line[peak])/2
    if half<=0:
        return None
    below = np.flatnonzero(line<=half)
    if not len(below):
        return None
    n = len(line)
    distances = (below-peak)%n
    crossings = []
    for direction,distance in ((1,int(distances.min())),(-1,n-int(distances.max()))):
        inside = float(line[(peak+direction*(distance-1))%n])
        outside = float(line[(peak+direction*distance)%n])
        crossings.append(distance-1+(inside-half)/(inside-outside))
    return float(sum(crossings)*dt)


def resolved_pulse_peaks(power):
    """Up to three disjoint half-maximum lobes; reject CW and numerical tails."""
    power = np.asarray(power)
    if len(power)<3 or not np.isfinite(power).all() or np.max(power)<=0:
        return []
    top = float(np.max(power))
    if np.min(power)>top/2:
        return []
    candidates = np.flatnonzero((power>np.roll(power,1)) & (power>=np.roll(power,-1)) & (power>=top*1e-8))
    candidates = candidates[np.argsort(-power[candidates],kind='stable')]
    occupied = np.zeros(len(power),dtype=bool)
    peaks = []
    for peak in candidates[:64]:
        below = np.flatnonzero(power<=power[peak]/2)
        if not len(below):continue
        distances = (below-peak)%len(power)
        left,right = len(power)-int(distances.max()),int(distances.min())
        support = (np.arange(-left+1,right)+peak)%len(power)
        if np.any(occupied[support]) or np.max(power[support])>power[peak]*(1+1e-12):
            continue
        peaks.append(int(peak));occupied[support]=True
        if len(peaks)==3:break
    return sorted(peaks)


def bounded_fwhm_ps(line, dt):
    """FWHM inside a pulse basin, without wrapping across a different pulse."""
    peak = int(np.argmax(line))
    half = float(line[peak])/2
    if half<=0:return None
    left = np.flatnonzero(line[:peak]<=half)
    right = np.flatnonzero(line[peak+1:]<=half)+peak+1
    if not len(left) or not len(right):return None
    a,b = int(left[-1]),int(right[0])
    lo = a+(half-line[a])/(line[a+1]-line[a])
    hi = b-1+(line[b-1]-half)/(line[b-1]-line[b])
    return float((hi-lo)*dt)


def separate_final_pulses(power, line, solver, initial_pulses):
    """Measure final basins and match pulses by their initial traveling direction."""
    power,line = np.asarray(power),np.asarray(line)
    peaks = resolved_pulse_peaks(power)
    result = {'count':len(peaks),'status':'missing','pulses':[None,None]}
    if len(initial_pulses)!=2 or not peaks:return result
    if len(peaks)>2:
        result['status']='ambiguous';return result
    n = len(power)
    if len(peaks)==2:
        cuts = []
        for start,stop in ((peaks[0],peaks[1]),(peaks[1],peaks[0]+n)):
            gap = np.arange(start+1,stop)
            values = power[gap%n]
            lows = np.flatnonzero(values==np.min(values))
            cuts.append(int(gap[lows[len(lows)//2]]%n))
        basins = []
        for peak in peaks:
            # Select the interval between cuts containing this peak.
            start,stop = cuts
            if (peak-start)%n>(stop-start)%n:start,stop=stop,start
            basins.append((start+1+np.arange((stop-start)%n))%n)
    else:
        # Unwrap the one surviving lobe around its minimum before measuring it.
        cut = int(np.argmin(power))
        basins = [(cut+1+np.arange(n))%n]
    measured = []
    for peak,indices in zip(peaks,basins):
        measured.append({'energy_pj':float(np.sum(power[indices])*solver.config.dt_ps),
            'fwhm_ps':bounded_fwhm_ps(np.r_[line[(indices[0]-1)%n],line[indices]],solver.config.dt_ps),
            'direction':cavity_sample_direction(solver,peak),
            'z_mm':cavity_sample_position(solver,peak),'peak_time_ps':float((peak+.5)*solver.config.dt_ps)})
    if len({p['direction'] for p in measured})!=len(measured):
        result['status']='ambiguous';return result
    result['status']='resolved' if len(measured)==2 else 'one_pulse'
    for value in measured:
        matches = [i for i,p in enumerate(initial_pulses)
                   if p.get('direction','right' if i==0 else 'left')==value['direction']]
        if len(matches)!=1:continue
        initial = matches[0]
        value.update(pulse=initial+1,initial_energy_pj=initial_pulses[initial]['energy_pj'],
                     energy_ratio=value['energy_pj']/initial_pulses[initial]['energy_pj'])
        result['pulses'][initial]=value
    return result


def pulse_profile(line, dt, requested_x_um, actual_x_um, window_ps):
    """Keep a bounded lineout with its peak and its original cavity time."""
    peak = int(np.argmax(line))
    n = len(line)
    # Circular travel-time coordinates keep a pulse continuous at the ring seam.
    offsets = (np.arange(n)-peak+n//2) % n-n//2
    def window_curve(width):
        width = min(width,n*dt) if width else n*dt
        selected = np.flatnonzero(abs(offsets)*dt <= width/2)
        selected = selected[np.argsort(offsets[selected])]
        count = len(selected)
        if count > 2000:
            keep = {int(selected[0]),int(selected[-1]),peak}
            for group in np.array_split(selected,500):
                keep.add(int(group[np.argmax(line[group])]))
                keep.add(int(group[np.argmin(line[group])]))
            selected = np.array(sorted(keep,key=lambda i:offsets[i]))
        return {'x':(offsets[selected]*dt).tolist(),'y':line[selected].tolist(),
                'window_ps':width,'samples_in_window':count}
    windows = {str(width):window_curve(width) for width in (20,50,100,250,500,0)}
    selected_window = windows.get(str(window_ps))
    if selected_window is None:
        selected_window = window_curve(window_ps)
    return {**selected_window,
        'actual_x_um':float(actual_x_um),'requested_x_um':requested_x_um,
        'peak_time_ps':(peak+.5)*dt,'roundtrip_ps':n*dt,'windows':windows,
        'fwhm_ps':pulse_fwhm_ps(line,dt)}


def final_observation(solver, scale, x_um, window_ps, *, initial_pulses=None):
    """Energy plus a bounded, peak-centered final lineout on an unchanged scale."""
    c = solver.config
    ix = int(np.argmin(abs(solver.x_um-x_um)))
    lines, powers, norm = [], [], 0.0
    for a in blocks(solver):
        intensity = abs(a)**2
        norm += float(np.sum(intensity))
        lines.append(intensity[:,ix]*scale)
        if initial_pulses is not None:powers.append(np.sum(intensity,axis=1)*scale*c.window_width_um/c.nx)
    energy = norm*c.window_width_um/c.nx*c.dt_ps*scale
    line = np.concatenate(lines)
    profile = pulse_profile(line,c.dt_ps,x_um,solver.x_um[ix],window_ps)
    if initial_pulses is not None:
        return energy,profile,separate_final_pulses(np.concatenate(powers),line,solver,initial_pulses)
    return energy,profile


class PulseSweep:
    def __init__(self, plan, directory):
        self.plan = copy.deepcopy(plan)
        self.directory = directory
        self.completed = []
        self.initial_profile = None
        self.status = 'running'
        self.current = self._create(0)  # Validate pulse before replacing an old sweep.
        self.started = time.monotonic()

    def _create(self, index):
        config = Configuration.from_dict(self.plan['config'])
        pulse = dict(self.plan['pulse'])
        parameter, value = self.plan['parameter'], self.plan['values'][index]
        if parameter == 'initial_energy_pj':
            pulse['energy_pj'] = value
        elif parameter == 'duration_ps':
            pulse['duration_ps'] = value
        else:
            config = config.changed(**{parameter:value})
        bench = BeamTest(config, pulse, self.directory)
        self.carrier_history = CarrierHistory(bench.solver,self.plan['steps'],self.plan.get('profile_x_um',0))
        return bench

    def state(self):
        index = len(self.completed)
        return {'status': self.status, 'plan': copy.deepcopy(self.plan),
                'completed': copy.deepcopy(self.completed), 'total': len(self.plan['values']),
                'initial_profile': copy.deepcopy(self.initial_profile),
                'current_value': self.plan['values'][index] if index < len(self.plan['values']) else None,
                'current_step': self.current.solver.step_number if self.current else 0,
                'steps': self.plan['steps']}

    def advance(self, batch=256):
        if self.status != 'running':
            return
        index = len(self.completed)
        value = self.plan['values'][index]
        try:
            if self.current is None:
                self.current = self._create(index)
                self.started = time.monotonic()
            b = self.current
            s, c = b.solver, b.solver.config
            start = s.step_number
            s.advance(min(batch, len(s.probe_traces), self.plan['steps'] - start))
            self.carrier_history.collect(s,start)
            if s.step_number < self.plan['steps']:
                return
            x_um = self.plan.get('profile_x_um', 0)
            window_ps = self.plan.get('profile_window_ps', 100)
            separated = None
            if len(b.pulses)==2:
                energy,profile,separated = final_observation(s,b.scale,x_um,window_ps,initial_pulses=b.pulses)
            else:
                energy,profile = final_observation(s,b.scale,x_um,window_ps)
            carrier_history = self.carrier_history.snapshot()
            if self.initial_profile is None:
                ix = int(np.argmin(abs(s.x_um-x_um)))
                self.initial_profile = pulse_profile(b.initial[:,ix]*b.scale, c.dt_ps,
                                                     x_um, s.x_um[ix], window_ps)
                self.initial_profile['energy_pj'] = b.energy
                self.initial_profile['duration_ps'] = b.fwhm
                self.initial_profile['pulse_count'] = len(b.pulses)
            self.completed.append({'value': value, 'status': 'complete', 'steps': s.step_number,
                'dt_ps': c.dt_ps, 'elapsed_ps': s.step_number*c.dt_ps,
                'initial_energy_pj': b.energy, 'initial_duration_ps': b.fwhm, 'energy_pj': energy,
                'initial_pulses': copy.deepcopy(b.pulses),
                'final_fwhm_ps': profile['fwhm_ps'],
                'final_pulses': separated['pulses'] if separated is not None else None,
                'pulse_detection': {key:value for key,value in separated.items() if key!='pulses'} if separated is not None else None,
                'energy_ratio': energy/b.energy, 'seconds': time.monotonic()-self.started,
                'warnings': list(b.warnings),'profile':profile,
                'carrier_history':carrier_history})
        except Exception as exc:
            self.completed.append({'value': value, 'status': 'failed', 'error': str(exc)})
        if len(self.completed) > index:
            self._release()
            if len(self.completed) == len(self.plan['values']):
                self.status = 'complete'

    def _release(self):
        if self.current:
            self.current.close()
            self.current = None

    def stop(self):
        if self.status == 'running':
            self.status = 'stopped'
            self._release()

    def close(self):
        self._release()


def run_pulse_sweep_worker(commands, events, directory):
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    sweep = None
    last_publish = 0.0

    def publish():
        nonlocal last_publish
        events.put({'kind': 'state', **(sweep.state() if sweep else
                    {'status': 'idle', 'completed': [], 'total': 0})})
        last_publish = time.monotonic()

    publish()
    try:
        while True:
            running = sweep is not None and sweep.status == 'running'
            try:
                message = commands.get(timeout=0 if running else .2)
            except queue.Empty:
                message = None
            if message:
                ident, action, payload = message
                if action == 'shutdown':
                    return
                try:
                    if action == 'start':
                        if running:
                            raise ValueError('Stop the pulse sweep before starting another')
                        replacement = PulseSweep(payload, directory)
                        if sweep:
                            sweep.close()
                        sweep = replacement
                    elif action == 'stop':
                        if sweep:
                            sweep.stop()
                    elif action != 'inspect':
                        raise ValueError('Unknown pulse sweep command')
                    publish()
                    events.put({'kind': 'reply', 'id': ident, 'ok': True, 'result': {}})
                except Exception as exc:
                    events.put({'kind': 'reply', 'id': ident, 'ok': False, 'error': str(exc)})
            if sweep and sweep.status == 'running':
                count = len(sweep.completed)
                sweep.advance()
                if len(sweep.completed) != count or time.monotonic()-last_publish >= 1:
                    publish()
    finally:
        if sweep:
            sweep.close()
