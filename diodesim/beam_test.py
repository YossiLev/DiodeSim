"""Isolated deterministic single-pulse tests of the production traveling-wave solver."""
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


def put_material(solver, values, direction):
    c = solver.config
    field = solver.plus if direction == 1 else solver.minus
    if c.temporal_substeps == 1:
        field[:] = values if direction == 1 else values[::-1]
        return
    history = solver.plus_history if direction == 1 else solver.minus_history
    history.fill(0)
    for k in range(c.temporal_substeps):
        v = values[:-1].reshape(c.nz-1,c.temporal_substeps,c.nx)[:,k]
        if direction == 1:
            history[c.temporal_substeps-1-k,:-1] = v
        else:
            history[c.temporal_substeps-1-k,:0:-1] = v
    if direction == 1:
        history[-1,-1] = values[-1]
    else:
        history[-1,0] = values[-1]
    field[:] = history[-1]


class BeamTest:
    def __init__(self, config, spec, directory):
        if not isinstance(spec,dict):
            raise ValueError('Pulse definition must be an object')
        self.spec = dict(spec)
        # Accept old API pulse definitions by promoting their scale into config.
        if 'power_scale' in spec:
            config = config.changed(power_density_scale=number(spec,'power_scale',1,1e-15,1e15))
        self.scale = config.power_density_scale
        self.energy = number(spec,'energy_pj',1,1e-15,1e12)
        self.width = number(spec,'width_um',60,1e-6,1e7)
        self.order = number(spec,'order',0,0,3)
        if int(self.order) != self.order:
            raise ValueError('HG order must be 0, 1, 2 or 3')
        self.order = int(self.order)
        options = {}
        for key, default in [('gain_enabled',False),('absorber_enabled',False),('passive_losses_enabled',False)]:
            value = spec.get(key,default)
            if not isinstance(value,bool):
                raise ValueError('Test switches must be boolean')
            options[key] = value
        # Noise sources are disabled; copy parameters, never the main dynamic state.
        self.solver = s = TravelingWaveSolver(config.changed(noise_amplitude=0),test_options=options)
        c = s.config
        self.fwhm = number(spec,'duration_ps',max(10,4*c.dt_ps),2*c.dt_ps,c.roundtrip_steps*c.dt_ps/8)
        self.direction = spec.get('direction','right')
        if self.direction not in ('right','left'):
            raise ValueError('Choose right or left propagation')
        left_mm, right_mm = [v*c.dt_ps*C_MM_PS/2 for v in c.delay_steps]
        self.position = number(spec,'position_mm',0,-left_mm,c.length_mm+right_mm)
        chip_ps = c.length_mm*c.group_index/C_MM_PS
        right_ps = c.delay_steps[1]*c.dt_ps
        if self.position < 0:
            distance = -self.position/C_MM_PS
            center = c.roundtrip_steps*c.dt_ps-distance if self.direction=='right' else 2*chip_ps+right_ps+distance
        elif self.position > c.length_mm:
            distance = (self.position-c.length_mm)/C_MM_PS
            center = chip_ps+distance if self.direction=='right' else chip_ps+right_ps-distance
        else:
            center = self.position*c.group_index/C_MM_PS if self.direction=='right' else chip_ps+right_ps+(c.length_mm-self.position)*c.group_index/C_MM_PS
        self.center_ps = center % (c.roundtrip_steps*c.dt_ps)
        self.warnings = [
            'pJ uses the supplied W/(µm·a.u.) conversion; material saturation and carrier exchange are not physically calibrated.',
            'Arm fields use facet-referred lumped optics, not local profiles between individual lenses. z placement is approximate at the material-section/substep grid resolution.',
            'Stored-field energy excludes duplicate caches and old FIR overlap; finite FIR memory/projection can affect its conservation.']
        if self.fwhm < 8*c.dt_ps:
            self.warnings.append('Pulse has fewer than 8 time samples per FWHM; refine time sampling for quantitative comparisons.')
        if self.width*math.sqrt(2*self.order+1) > .35*c.window_width_um:
            self.warnings.append('Transverse mode approaches the finite lateral window; check truncation and sampling.')
        h = np.polynomial.hermite.hermval(np.sqrt(2)*s.x_um/self.width,[0]*self.order+[1])
        mode = h*np.exp(-(s.x_um/self.width)**2)
        mode_area = float(np.sum(abs(mode)**2)*c.window_width_um/c.nx)
        if not math.isfinite(mode_area) or mode_area <= 1e-300:
            raise ValueError('Lateral mode is unresolved; increase width or refine nx')
        mode /= math.sqrt(mode_area)
        period = c.roundtrip_steps*c.dt_ps
        def envelope(indices):
            delta = ((np.asarray(indices)+.5)*c.dt_ps-self.center_ps+period/2)%period-period/2
            return np.exp(-2*math.log(2)*(delta/self.fwhm)**2)
        def free_mode(z):
            return np.fft.ifft(np.fft.fft(mode)*np.exp(-1j*s.kx**2*z*1e-3/(2*s.kvac*c.effective_index)))
        # Back-propagate the desired entrance mode. These maps include finite
        # windows and numerical band limits: inverting their small singular values
        # manufactures large fields that are discarded on the first arm passage.
        # On equal-pitch facet grids the adjoint is backward propagation, and
        # equals the inverse for a lossless, fully represented unitary map.
        def arm_mode(side):
            arm = getattr(s,side)
            if arm.delay_only:
                return mode.astype(complex)
            if arm.spatial is not None:
                matrix = arm.spatial.operator
            else:
                phase = np.exp(.5j*s.kvac*getattr(c,side+'_c_inv_m')*(s.x_um*1e-6)**2)
                matrix = np.fft.ifft(np.fft.fft(np.eye(c.nx),axis=0)*arm.transfer[:,None],axis=0)*phase[:,None]
            value = matrix.conj().T @ mode
            residual = np.linalg.norm(matrix@value-mode)/np.linalg.norm(mode)
            if residual > .01:
                self.warnings.append(f'{side} arm back-propagated input mode differs at the diode entrance because of finite-window/sampling limits (relative error {residual:.3g}).')
            return value
        sizes = [len(material_rows(s,1)),len(s.right.buffer)+len(s.right.kernel)//2,
                 len(material_rows(s,-1)),len(s.left.buffer)+len(s.left.kernel)//2]
        if sum(sizes) != c.roundtrip_steps:
            raise RuntimeError('Test cavity storage does not match round-trip sampling')
        offset = 0
        for direction in (1,-1):
            idx = 0 if direction==1 else 2
            start = sum(sizes[:idx])
            distances = s.z_mm if direction==1 else c.length_mm-s.z_mm[::-1]
            profiles = np.array([free_mode(z) for z in distances])
            values = np.empty((sizes[idx],c.nx),complex)
            for j in range(c.nz-1):
                a,b=j*c.temporal_substeps,(j+1)*c.temporal_substeps
                values[a:b] = envelope(start+np.arange(a,b))[:,None]*profiles[j]
            values[-1] = envelope(start+sizes[idx]-1)*profiles[-1]
            put_material(s,values,direction)
        for side,idx in [('right',1),('left',3)]:
            arm = getattr(s,side)
            start = sum(sizes[:idx]); spatial = arm_mode(side)
            arm.buffer[:] = envelope(start+np.arange(len(arm.buffer)-1,-1,-1))[:,None]*spatial
            # Populate overlap consistently with continuation of this seed envelope.
            arm.history[:] = envelope(start+len(arm.buffer)+np.arange(len(arm.history)-1,-1,-1))[:,None]*spatial
            arm.index=arm.hindex=0;arm.cache_index=arm.block_size
        # Normalize once, using all unique numerical storage cells. Never
        # renormalize evolved fields or independently scale comparison traces.
        norm = sum(float(np.sum(abs(v)**2)) for v in blocks(s))*c.window_width_um/c.nx*c.dt_ps*self.scale
        if not math.isfinite(norm) or norm <= 0:
            raise ValueError('Pulse cannot be represented on this grid')
        factor = math.sqrt(self.energy/norm)
        for array in (s.plus,s.minus,s.plus_history,s.minus_history,s.left.buffer,s.right.buffer,s.left.history,s.right.history):
            array *= factor
        self.temp = tempfile.TemporaryDirectory(prefix='beam-test-',dir=directory)
        self.initial = np.memmap(Path(self.temp.name)/'initial.bin',mode='w+',dtype=np.float64,shape=(c.roundtrip_steps,c.nx))
        offset=0
        for values in blocks(s):
            self.initial[offset:offset+len(values)] = abs(values)**2
            offset+=len(values)
        self.initial.flush()

    def snapshot(self, x_um=0, shift_ps=0, view_ps=100, plot_shift_ps=0):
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
        return {'status':'paused','step':s.step_number,'dt_ps':c.dt_ps,'roundtrip_steps':c.roundtrip_steps,
                'roundtrip_ps':n*c.dt_ps,'time_ps':s.step_number*c.dt_ps,'config':c.to_dict(),'spec':self.spec,
                'test_options':s.test_options,'warnings':self.warnings,'initial_energy_pj':initial_energy,
                'energy_pj':energy,'energy_ratio':energy/initial_energy,'requested_x_um':x_um,'actual_x_um':float(s.x_um[ix]),
                'initial':curve(initial,0),'current':curve(current,shift_ps),
                'diode_sections':diode_sections,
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
    bench=None;target=None;x=shift=plot_shift=0.0;view=100.0
    def publish(kind='state'):
        data={'kind':kind,'status':'running' if target is not None else 'paused',
              'progress':{'step':bench.solver.step_number,'target_step':target} if bench else {}}
        if kind=='state':
            data['snapshot']=bench.snapshot(x,shift,view,plot_shift) if bench else None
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
                        bench=replacement;x=shift=plot_shift=0.0;view=100.0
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
                        x,shift,view,plot_shift=new_x,new_shift,new_view,new_plot_shift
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
