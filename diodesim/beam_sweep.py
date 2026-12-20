"""Independent fresh-pulse sweeps, keeping only small per-point result records."""
import copy
import queue
import signal
import time

import numpy as np

from .beam_test import BeamTest, blocks
from .config import Configuration


class PulseSweep:
    def __init__(self, plan, directory):
        self.plan = copy.deepcopy(plan)
        self.directory = directory
        self.completed = []
        self.status = 'running'
        self.current = self._create(0)  # Validate pulse before replacing an old sweep.
        self.started = time.monotonic()

    def _create(self, index):
        config = Configuration.from_dict(self.plan['config']).changed(
            **{self.plan['parameter']: self.plan['values'][index]})
        return BeamTest(config, self.plan['pulse'], self.directory)

    def state(self):
        index = len(self.completed)
        return {'status': self.status, 'plan': copy.deepcopy(self.plan),
                'completed': copy.deepcopy(self.completed), 'total': len(self.plan['values']),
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
            s.advance(min(batch, self.plan['steps'] - s.step_number))
            if s.step_number < self.plan['steps']:
                return
            energy = sum(float(np.sum(abs(a)**2)) for a in blocks(s)) * c.window_width_um/c.nx*c.dt_ps*b.scale
            self.completed.append({'value': value, 'status': 'complete', 'steps': s.step_number,
                'dt_ps': c.dt_ps, 'elapsed_ps': s.step_number*c.dt_ps,
                'initial_energy_pj': b.energy, 'energy_pj': energy,
                'energy_ratio': energy/b.energy, 'seconds': time.monotonic()-self.started,
                'warnings': list(b.warnings)})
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
