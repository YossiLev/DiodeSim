"""Isolated deterministic pulse tests of the production traveling-wave solver."""
import copy
import math
import queue
import signal
import tempfile
from pathlib import Path

import numpy as np

from .config import Configuration, C_MM_PS
from .solver import TravelingWaveSolver


def number(data, key, default, lo, hi):
    value = data.get(key, default)
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f'{key} must be finite and between {lo} and {hi}')
    return float(value)


def material_rows(solver, direction):
    c = solver.config
    field = solver.plus if direction == 1 else solver.minus
    if c.temporal_substeps == 1:
        return field if direction == 1 else field[::-1]
    history = solver.plus_history if direction == 1 else solver.minus_history
    order = (solver.step_number-1-np.arange(c.temporal_substeps)) % c.temporal_substeps
    planes = history[order, :-1] if direction == 1 else history[order, :0:-1]
    terminal = field[-1:] if direction == 1 else field[:1]
    return np.concatenate((planes.transpose(1,0,2).reshape(-1,c.nx), terminal))


def arm_rows(arm):
    # Compensating half-FIR delay represents actual cells; the older overlap and
    # filtered look-ahead cache are algorithmic duplicates, not additional light.
    half = len(arm.kernel)//2
    tail = arm.history[(arm.hindex-half+np.arange(half)) % len(arm.history)]
    future = arm.buffer[(arm.index+np.arange(len(arm.buffer))) % len(arm.buffer)]
    return np.concatenate((tail, future))[::-1]


def blocks(solver):
    yield material_rows(solver, 1)
    yield arm_rows(solver.right)
    yield material_rows(solver, -1)
    yield arm_rows(solver.left)


def arm_sample_positions(config, side, samples, delay):
    travel = np.asarray(samples)+1-config.temporal_substeps/2
    distance = np.minimum(travel,delay-travel)
    distance = C_MM_PS*config.dt_ps*distance/np.where(distance<0,config.group_index,1)
    z = config.length_mm+distance if side=='right' else -distance
    return z,travel<=delay/2


def cavity_sample_position(solver, index):
    """Physical z from the left facet for one unfolded unique-residence sample."""
    c = solver.config
    count = (c.nz-1)*c.temporal_substeps+1
    right = len(solver.right.buffer)+len(solver.right.kernel)//2
    dz = c.length_mm/c.nz
    if index<count:
        return float(dz/2+index*dz/c.temporal_substeps)
    index -= count
    if index<right:
        return float(arm_sample_positions(c,'right',index,c.delay_steps[1])[0])
    index -= right
    if index<count:
        return float(c.length_mm-dz/2-index*dz/c.temporal_substeps)
    index -= count
    return float(arm_sample_positions(c,'left',index,c.delay_steps[0])[0])


def cavity_sample_direction(solver, index):
    """Traveling direction at a unique-residence sample, including arm returns."""
    c = solver.config
    count = (c.nz-1)*c.temporal_substeps+1
    right = len(solver.right.buffer)+len(solver.right.kernel)//2
    if index<count:return 'right'
    index -= count
    if index<right:
        outgoing = arm_sample_positions(c,'right',index,c.delay_steps[1])[1]
        return 'right' if outgoing else 'left'
    index -= right
    if index<count:return 'left'
    index -= count
    outgoing = arm_sample_positions(c,'left',index,c.delay_steps[0])[1]
    return 'left' if outgoing else 'right'


def spatial_lineout(solver, scale, x_um, half_range_mm, *, intensity=None):
    """Fold current fields or a fixed residence-intensity map onto physical z."""
    s,c = solver,solver.config
    if not math.isfinite(x_um) or abs(x_um)>c.window_width_um/2:
        raise ValueError('Choose a finite spatial lineout x inside the lateral window')
    if not math.isfinite(half_range_mm) or not 0<half_range_mm<=1e9:
        raise ValueError('Spatial half-range must be greater than zero and at most 1e9 mm')
    ix = int(np.argmin(abs(s.x_um-x_um)))
    dz = c.length_mm/c.nz
    count = (c.nz-1)*c.temporal_substeps+1
    material_z = dz/2+np.arange(count)*dz/c.temporal_substeps
    right_count = len(s.right.buffer)+len(s.right.kernel)//2
    parts = {1:[],-1:[]}
    for direction in (1,-1):
        field = s.plus if direction==1 else s.minus
        if intensity is not None:
            start = 0 if direction==1 else count+right_count
            power = np.asarray(intensity[start:start+count,ix])*scale
        elif c.temporal_substeps==1:
            values = field[:,ix] if direction==1 else field[::-1,ix]
        else:
            history = s.plus_history if direction==1 else s.minus_history
            order = (s.step_number-1-np.arange(c.temporal_substeps))%c.temporal_substeps
            planes = history[order,:-1,ix] if direction==1 else history[order,:0:-1,ix]
            terminal = field[-1:,ix] if direction==1 else field[:1,ix]
            values = np.concatenate((planes.T.reshape(-1),terminal))
        if intensity is None:power = abs(values)**2*scale
        parts[direction].append((material_z,power if direction==1 else power[::-1]))
    for side,delay in zip(('left','right'),c.delay_steps):
        arm = getattr(s,side)
        half = len(arm.kernel)//2
        size = len(arm.buffer)+half
        if intensity is not None:
            start = count if side=='right' else 2*count+right_count
            power = np.asarray(intensity[start:start+size,ix])*scale
        else:
            tail = arm.history[(arm.hindex-half+np.arange(half))%len(arm.history),ix]
            future = arm.buffer[(arm.index+np.arange(len(arm.buffer)))%len(arm.buffer),ix]
            values = np.concatenate((tail,future))[::-1]
            power = abs(values)**2*scale
        # Extra K-1 arm samples represent the two material half-section transits.
        z,outgoing = arm_sample_positions(c,side,np.arange(size),delay)
        direction = 1 if side=='right' else -1
        parts[direction].append((z[outgoing],power[outgoing]))
        parts[-direction].append((z[~outgoing],power[~outgoing]))
    def ordered(pieces):
        z = np.concatenate([piece[0] for piece in pieces])
        power = np.concatenate([piece[1] for piece in pieces])
        z,indices = np.unique(z,return_index=True)
        return z,power[indices]
    plus_z,plus = ordered(parts[1])
    minus_z,minus = ordered(parts[-1])
    center = c.length_mm/2
    limits = [-c.delay_steps[0]*c.dt_ps*C_MM_PS/2,
              c.length_mm+c.delay_steps[1]*c.dt_ps*C_MM_PS/2]
    lo,hi = max(center-half_range_mm,limits[0]),min(center+half_range_mm,limits[1])
    transition = c.gain_length_mm if c.orientation=='absorber_right' else c.absorber_length_mm
    landmarks = np.array([lo,hi,0,transition,c.length_mm,center])
    landmarks = landmarks[(landmarks>=lo)&(landmarks<=hi)]
    z = np.unique(np.r_[plus_z,minus_z,landmarks])
    z = z[(z>=lo)&(z<=hi)]
    # Subtracting the center can merge coordinates at floating-point precision.
    _,unique = np.unique(z-center,return_index=True)
    z = z[unique]
    rightward = np.interp(z,plus_z,plus)
    leftward = np.interp(z,minus_z,minus)
    total = rightward+leftward
    chosen = np.arange(len(z))
    if len(z)>2000:
        keep = set(np.searchsorted(z,landmarks).tolist())
        for group in np.array_split(chosen,300):
            for values in (rightward,leftward,total):
                keep.add(int(group[np.argmax(values[group])]))
                keep.add(int(group[np.argmin(values[group])]))
        chosen = np.array(sorted(keep))
    sections = []
    start = -center
    for section in (('gain','absorber') if c.orientation=='absorber_right' else ('absorber','gain')):
        end = start+getattr(c,section+'_length_mm')
        sections.append({'start':start,'end':end,'section':section})
        start = end
    return {'z_mm':(z[chosen]-center).tolist(),'total':total[chosen].tolist(),
            'rightward':rightward[chosen].tolist(),'leftward':leftward[chosen].tolist(),
            'requested_x_um':x_um,'actual_x_um':float(s.x_um[ix]),'half_range_mm':half_range_mm,
            'diode_sections':sections,'cavity_limits_mm':[limit-center for limit in limits],
            'center_from_left_facet_mm':center}


def put_material(solver, values, direction, *, add=False):
    c = solver.config
    field = solver.plus if direction == 1 else solver.minus
    if c.temporal_substeps == 1:
        ordered = values if direction == 1 else values[::-1]
        if add:field += ordered
        else:field[:] = ordered
        return
    history = solver.plus_history if direction == 1 else solver.minus_history
    if not add:history.fill(0)
    for k in range(c.temporal_substeps):
        v = values[:-1].reshape(c.nz-1,c.temporal_substeps,c.nx)[:,k]
        if direction == 1:
            if add:history[c.temporal_substeps-1-k,:-1] += v
            else:history[c.temporal_substeps-1-k,:-1] = v
        else:
            if add:history[c.temporal_substeps-1-k,:0:-1] += v
            else:history[c.temporal_substeps-1-k,:0:-1] = v
    if direction == 1:
        if add:history[-1,-1] += values[-1]
        else:history[-1,-1] = values[-1]
    else:
        if add:history[-1,0] += values[-1]
        else:history[-1,0] = values[-1]
    field[:] = history[-1]


def add_seed_pulse(s, pulse, scale, warnings):
    """Normalize one seed, then add it to the existing fields without rescaling them."""
    c = s.config
    width,order = pulse['width_um'],pulse['order']
    if pulse['duration_ps'] < 8*c.dt_ps:
        warnings.append('Pulse has fewer than 8 time samples per FWHM; refine time sampling for quantitative comparisons.')
    if width*math.sqrt(2*order+1) > .35*c.window_width_um:
        warnings.append('Transverse mode approaches the finite lateral window; check truncation and sampling.')
    h = np.polynomial.hermite.hermval(np.sqrt(2)*s.x_um/width,[0]*order+[1])
    mode = h*np.exp(-(s.x_um/width)**2)
    area = float(np.sum(abs(mode)**2)*c.window_width_um/c.nx)
    if not math.isfinite(area) or area <= 1e-300:
        raise ValueError('Lateral mode is unresolved; increase width or refine nx')
    mode /= math.sqrt(area)
    period = c.roundtrip_steps*c.dt_ps
    def envelope(indices):
        delta = ((np.asarray(indices)+.5)*c.dt_ps-pulse['center_ps']+period/2)%period-period/2
        return np.exp(-2*math.log(2)*(delta/pulse['duration_ps'])**2)
    def free_mode(z):
        return np.fft.ifft(np.fft.fft(mode)*np.exp(-1j*s.kx**2*z*1e-3/(2*s.kvac*c.effective_index)))
    def arm_mode(side):
        arm = getattr(s,side)
        if arm.delay_only:
            return mode.astype(complex)
        if arm.spatial is not None:
            matrix = arm.spatial.operator
        else:
            phase = np.exp(.5j*s.kvac*getattr(c,side+'_c_inv_m')*(s.x_um*1e-6)**2)
            matrix = np.fft.ifft(np.fft.fft(np.eye(c.nx),axis=0)*arm.transfer[:,None],axis=0)*phase[:,None]
        # Use the adjoint rather than amplifying discarded finite-window modes.
        value = matrix.conj().T @ mode
        residual = np.linalg.norm(matrix@value-mode)/np.linalg.norm(mode)
        if residual > .01:
            warnings.append(f'{side} arm back-propagated input mode differs at the diode entrance because of finite-window/sampling limits (relative error {residual:.3g}).')
        return value
    sizes = [len(material_rows(s,1)),len(s.right.buffer)+len(s.right.kernel)//2,
             len(material_rows(s,-1)),len(s.left.buffer)+len(s.left.kernel)//2]
    if sum(sizes) != c.roundtrip_steps:
        raise RuntimeError('Test cavity storage does not match round-trip sampling')
    profiles = {direction:np.array([free_mode(z) for z in
        (s.z_mm if direction==1 else c.length_mm-s.z_mm[::-1])]) for direction in (1,-1)}
    arm_modes = {side:arm_mode(side) for side in ('right','left')}
    def values(idx):
        start = sum(sizes[:idx])
        if idx in (1,3):
            return envelope(start+np.arange(sizes[idx]))[:,None]*arm_modes['right' if idx==1 else 'left']
        spatial = profiles[1 if idx==0 else -1]
        result = np.empty((sizes[idx],c.nx),complex)
        for j in range(c.nz-1):
            a,b = j*c.temporal_substeps,(j+1)*c.temporal_substeps
            result[a:b] = envelope(start+np.arange(a,b))[:,None]*spatial[j]
        result[-1] = envelope(start+sizes[idx]-1)*spatial[-1]
        return result
    # Count only unique storage cells, excluding old FIR overlap and look-ahead.
    # Generate one block at a time, so a second pulse needs no second solver/state.
    norm = sum(float(np.sum(abs(values(idx))**2)) for idx in range(4))*c.window_width_um/c.nx*c.dt_ps*scale
    if not math.isfinite(norm) or norm <= 0:
        raise ValueError('Pulse cannot be represented on this grid')
    factor = math.sqrt(pulse['energy_pj']/norm)
    for idx,direction in ((0,1),(2,-1)):
        put_material(s,values(idx)*factor,direction,add=True)
    for side,idx in (('right',1),('left',3)):
        arm = getattr(s,side)
        start = sum(sizes[:idx])
        arm.buffer += factor*(envelope(start+np.arange(len(arm.buffer)-1,-1,-1))[:,None]*arm_modes[side])
        arm.history += factor*(envelope(start+len(arm.buffer)+np.arange(len(arm.history)-1,-1,-1))[:,None]*arm_modes[side])
        arm.index=arm.hindex=0
        arm.cache_index=arm.block_size


class BeamTest:
    def __init__(self, config, spec, directory):
        if not isinstance(spec,dict):
            raise ValueError('Pulse definition must be an object')
        self.spec = copy.deepcopy(spec)
        # Accept old API pulse definitions by promoting their scale into config.
        if 'power_scale' in spec:
            config = config.changed(power_density_scale=number(spec,'power_scale',1,1e-15,1e15))
        self.scale = config.power_density_scale
        self.initial_state = spec.get('initial_state',spec.get('direction','right'))
        if self.initial_state not in ('right','left','opposing'):
            raise ValueError('Choose rightward, leftward or two opposing pulses')
        options = {}
        for key, default in [('gain_enabled',False),('absorber_enabled',False),('passive_losses_enabled',False)]:
            value = spec.get(key,default)
            if not isinstance(value,bool):
                raise ValueError('Test switches must be boolean')
            options[key] = value
        # Noise sources are disabled; copy parameters, never the main dynamic state.
        self.solver = s = TravelingWaveSolver(config.changed(noise_amplitude=0),test_options=options)
        c = s.config
        left_mm,right_mm = [v*c.dt_ps*C_MM_PS/2 for v in c.delay_steps]
        chip_ps = c.length_mm*c.group_index/C_MM_PS
        right_ps = c.delay_steps[1]*c.dt_ps
        period = c.roundtrip_steps*c.dt_ps
        def definition(data,direction,defaults):
            if not isinstance(data,dict):
                raise ValueError('Second pulse definition must be an object')
            pulse = {key:number(data,key,default,lo,hi) for key,default,lo,hi in (
                ('energy_pj',defaults.get('energy_pj',1),1e-15,1e12),
                ('width_um',defaults.get('width_um',60),1e-6,1e7),
                ('duration_ps',defaults.get('duration_ps',max(10,4*c.dt_ps)),2*c.dt_ps,period/8),
                ('position_mm',defaults.get('position_mm',0),-left_mm,c.length_mm+right_mm),
                ('order',defaults.get('order',0),0,3))}
            if int(pulse['order'])!=pulse['order']:
                raise ValueError('HG order must be 0, 1, 2 or 3')
            pulse['order'] = int(pulse['order'])
            pulse['direction'] = direction
            z = pulse['position_mm']
            if z<0:
                distance = -z/C_MM_PS
                center = period-distance if direction=='right' else 2*chip_ps+right_ps+distance
            elif z>c.length_mm:
                distance = (z-c.length_mm)/C_MM_PS
                center = chip_ps+distance if direction=='right' else chip_ps+right_ps-distance
            else:
                center = z*c.group_index/C_MM_PS if direction=='right' else chip_ps+right_ps+(c.length_mm-z)*c.group_index/C_MM_PS
            pulse['center_ps'] = center%period
            return pulse
        first = definition(spec,'right' if self.initial_state=='opposing' else self.initial_state,{})
        self.pulses = [first]
        if self.initial_state=='opposing':
            second = spec.get('second_pulse',{})
            if not isinstance(second,dict):
                raise ValueError('Second pulse definition must be an object')
            if second.get('direction','left')!='left':
                raise ValueError('The second opposing pulse must be leftward')
            defaults = {**first,'position_mm':c.length_mm-first['position_mm']}
            self.pulses.append(definition(second,'left',defaults))
        self.energy = sum(pulse['energy_pj'] for pulse in self.pulses)
        self.width,self.order = first['width_um'],first['order']
        self.fwhm,self.direction = first['duration_ps'],first['direction']
        self.position,self.center_ps = first['position_mm'],first['center_ps']
        self.warnings = [
            'pJ uses the supplied W/(µm·a.u.) conversion; material saturation and carrier exchange are not physically calibrated.',
            'Arm fields use facet-referred lumped optics, not local profiles between individual lenses. z placement is approximate at the material-section/substep grid resolution.',
            'Stored-field energy excludes duplicate caches and old FIR overlap; finite FIR memory/projection can affect its conservation.']
        for i,pulse in enumerate(self.pulses):
            warnings = []
            add_seed_pulse(s,pulse,self.scale,warnings)
            self.warnings.extend((f'Pulse {i+1}: '+warning if len(self.pulses)>1 else warning) for warning in warnings)
        # Two seeds are a linear complex-field superposition. Usually opposing
        # branches do not overlap. If they overlap near a mirror, retain their
        # interference instead of rescaling the combined fields to a chosen total.
        actual = sum(float(np.sum(abs(v)**2)) for v in blocks(s))*c.window_width_um/c.nx*c.dt_ps*self.scale
        if not math.isclose(actual,self.energy,rel_tol=1e-8):
            self.warnings.append('Initial seed envelopes overlap on the same traveling branch; combined stored energy includes their coherent overlap.')
            self.energy = actual
        self.temp = tempfile.TemporaryDirectory(prefix='beam-test-',dir=directory)
        self.initial = np.memmap(Path(self.temp.name)/'initial.bin',mode='w+',dtype=np.float64,shape=(c.roundtrip_steps,c.nx))
        offset=0
        for values in blocks(s):
            self.initial[offset:offset+len(values)] = abs(values)**2
            offset+=len(values)
        self.initial.flush()

    def snapshot(self, x_um=0, shift_ps=0, view_ps=100, plot_shift_ps=0,
                 spatial_x_um=0, spatial_half_range_mm=20):
        s,c = self.solver,self.solver.config
        if not math.isfinite(x_um) or abs(x_um)>c.window_width_um/2 or not math.isfinite(shift_ps) or not math.isfinite(view_ps) or view_ps<0 or not math.isfinite(plot_shift_ps):
            raise ValueError('Choose finite lineout coordinates inside the lateral window')
        ix = int(np.argmin(abs(s.x_um-x_um)))
        initial = np.asarray(self.initial[:,ix],dtype=float)*self.scale
        line=[];norm=0
        for values in blocks(s):
            line.append(abs(values[:,ix])**2*self.scale)
            norm += float(np.sum(abs(values)**2))
        current=np.concatenate(line)
        initial_energy=float(np.sum(self.initial,dtype=np.float64))*c.window_width_um/c.nx*c.dt_ps*self.scale
        energy=norm*c.window_width_um/c.nx*c.dt_ps*self.scale
        n=len(current); period=n*c.dt_ps
        axis=(np.arange(n)+.5)*c.dt_ps
        def curve(values, shift):
            times=axis+shift+plot_shift_ps
            if view_ps:
                times=self.center_ps+(times-self.center_ps+period/2)%period-period/2
                chosen=np.flatnonzero(abs(times-self.center_ps)<=min(view_ps,period)/2)
                chosen=chosen[np.argsort(times[chosen])]
            else:
                chosen=np.arange(n)
                if plot_shift_ps:
                    times=times % period
                    chosen=chosen[np.argsort(times)]
            if len(chosen)>2000:
                keep={int(chosen[0]),int(chosen[-1])}
                for block in np.array_split(chosen,500):
                    keep.add(int(block[np.argmax(values[block])]))
                    keep.add(int(block[np.argmin(values[block])]))
                chosen=np.array(sorted(keep,key=lambda i:times[i]))
            return {'x':times[chosen].tolist(),'y':values[chosen].tolist()}
        iz=np.arange(c.nz)
        xsel=np.arange(c.nx)
        carriers=s.carriers[np.ix_(iz,xsel)]
        chip_ps=c.length_mm*c.group_index/C_MM_PS
        forward_order=('gain','absorber') if c.orientation=='absorber_right' else ('absorber','gain')
        diode_sections=[]
        for start,order,direction in ((0,forward_order,'right'),
                (chip_ps+c.delay_steps[1]*c.dt_ps,forward_order[::-1],'left')):
            for section in order:
                end=start+getattr(c,section+'_length_mm')*c.group_index/C_MM_PS
                diode_sections.append({'start_ps':start,'end_ps':end,'section':section,'direction':direction})
                start=end
        spatial = spatial_lineout(s,self.scale,spatial_x_um,spatial_half_range_mm)
        initial_spatial = spatial_lineout(s,self.scale,spatial_x_um,spatial_half_range_mm,intensity=self.initial)
        spatial['initial'] = {key:initial_spatial[key] for key in ('z_mm','total')}
        return {'status':'paused','step':s.step_number,'dt_ps':c.dt_ps,'roundtrip_steps':c.roundtrip_steps,
                'roundtrip_ps':n*c.dt_ps,'time_ps':s.step_number*c.dt_ps,'config':c.to_dict(),'spec':self.spec,
                'initial_state':self.initial_state,'pulses':copy.deepcopy(self.pulses),
                'test_options':s.test_options,'warnings':self.warnings,'initial_energy_pj':initial_energy,
                'energy_pj':energy,'energy_ratio':energy/initial_energy,'requested_x_um':x_um,'actual_x_um':float(s.x_um[ix]),
                'initial':curve(initial,0),'current':curve(current,shift_ps),
                'diode_sections':diode_sections,
                'spatial':spatial,
                'center_ps':self.center_ps,'view_ps':view_ps,'plot_shift_ps':plot_shift_ps,
                'plot_bounds_ps':[self.center_ps-min(view_ps,period)/2,self.center_ps+min(view_ps,period)/2] if view_ps else [0,period],
                'peak_shift_ps':float(((np.argmax(initial)-np.argmax(current))*c.dt_ps+period/2)%period-period/2),
                'carriers':{'x_um':s.x_um[xsel].tolist(),'z_mm':s.z_mm[iz].tolist(),'values':carriers.tolist(),
                            'gain_mean':float(s.carriers[s.gain_mask].mean()),'absorber_mean':float(s.carriers[~s.gain_mask].mean())},
                'position_limits_mm':[-c.delay_steps[0]*c.dt_ps*C_MM_PS/2,c.length_mm+c.delay_steps[1]*c.dt_ps*C_MM_PS/2]}

    def close(self):
        if hasattr(self,'initial'):
            self.initial._mmap.close()
        if hasattr(self,'temp'):
            self.temp.cleanup()


def run_test_worker(commands, events, directory):
    signal.signal(signal.SIGINT,signal.SIG_IGN)
    bench=None;target=None;x=shift=plot_shift=spatial_x=0.0;view=100.0;spatial_range=20.0
    def publish(kind='state'):
        data={'kind':kind,'status':'running' if target is not None else 'paused',
              'progress':{'step':bench.solver.step_number,'target_step':target} if bench else {}}
        if kind=='state':
            data['snapshot']=bench.snapshot(x,shift,view,plot_shift,spatial_x,spatial_range) if bench else None
        events.put(data)
    publish()
    try:
        while True:
            try: message=commands.get(timeout=0 if target is not None else .2)
            except queue.Empty: message=None
            if message:
                ident,action,payload=message
                if action=='shutdown':return
                try:
                    if target is not None and action not in ('pause','inspect'):
                        raise ValueError('Wait or pause the test before changing it')
                    if action=='initialize':
                        replacement=BeamTest(Configuration.from_dict(payload.get('config',{})),payload.get('pulse',{}),directory)
                        if bench:bench.close()
                        bench=replacement;x=shift=plot_shift=spatial_x=0.0;view=100.0;spatial_range=20.0
                    elif action=='advance':
                        steps=payload.get('steps')
                        if not bench or type(steps) is not int or not 1<=steps<=20_000_000:
                            raise ValueError('Create a test and choose 1–20,000,000 steps')
                        target=bench.solver.step_number+steps
                    elif action=='lineout':
                        if not bench:raise ValueError('Create a test first')
                        new_x=number(payload,'x_um',x,-bench.solver.config.window_width_um/2,bench.solver.config.window_width_um/2)
                        new_shift=number(payload,'shift_ps',shift,-1e9,1e9)
                        new_view=number(payload,'view_ps',view,0,1e9)
                        new_plot_shift=number(payload,'plot_shift_ps',plot_shift,-1e9,1e9)
                        new_spatial_x=number(payload,'spatial_x_um',spatial_x,-bench.solver.config.window_width_um/2,bench.solver.config.window_width_um/2)
                        new_spatial_range=number(payload,'spatial_half_range_mm',spatial_range,1e-9,1e9)
                        x,shift,view,plot_shift=new_x,new_shift,new_view,new_plot_shift
                        spatial_x,spatial_range=new_spatial_x,new_spatial_range
                    elif action=='pause':target=None
                    elif action!='inspect':raise ValueError('Unknown test command')
                    publish('progress' if target is not None else 'state')
                    events.put({'kind':'reply','id':ident,'ok':True,'result':{}})
                except Exception as exc:
                    events.put({'kind':'reply','id':ident,'ok':False,'error':str(exc)})
            if target is not None:
                try:
                    bench.solver.advance(min(256,target-bench.solver.step_number))
                    if bench.solver.step_number>=target:
                        target=None;publish()
                    elif bench.solver.step_number%2048<256:publish('progress')
                except Exception as exc:
                    target=None
                    events.put({'kind':'failure','error':str(exc)})
    finally:
        if bench:bench.close()
