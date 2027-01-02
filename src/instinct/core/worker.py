"""Prioritized lease-aware worker and bounded in-process supervisor."""
from __future__ import annotations
import threading,time,uuid
from typing import Any
from instinct.core.task_runner import TaskRunner
from instinct.core.task_store import TaskStore
class WorkerLoop:
 def __init__(self,store:TaskStore,runner:TaskRunner,*,poll_interval_seconds=2.0,lease_seconds=30.0,worker_id=None):
  if poll_interval_seconds<=0 or lease_seconds<=0: raise ValueError("poll and lease intervals must be positive")
  self._store,self._runner=store,runner; self._poll_interval_seconds,self._lease_seconds=poll_interval_seconds,lease_seconds
  self.worker_id=worker_id or "worker-"+uuid.uuid4().hex; self._started=False; self._stop_requested=threading.Event(); self._lock=threading.RLock()
  self.last_heartbeat=None; self.last_error=None; self.completed_tasks=0
 @property
 def started(self):
  with self._lock:return self._started
 @property
 def health(self):
  with self._lock:return {"started":self._started,"worker_id":self.worker_id,"last_heartbeat":self.last_heartbeat,"last_error":self.last_error,"completed_tasks":self.completed_tasks}
 def start(self,*,recover_interrupted=True):
  with self._lock:
   if self._started:return 0
   recovered=self._store.recover_interrupted() if recover_interrupted else 0
   self._stop_requested.clear(); self._started=True; self.last_error=None; return recovered
 def run_once(self):
  with self._lock:
   if not self._started:raise RuntimeError("worker must be started before polling")
  self.last_heartbeat=time.time()
  try:
   task=self._runner.run_next(self.worker_id,self._lease_seconds)
   if task is not None:self.completed_tasks+=1
   return task
  except Exception as exc:
   self.last_error=f"{type(exc).__name__}: {str(exc)[:500]}"; raise
 def run_forever(self,stop_event=None):
  if not self.started:self.start()
  try:
   while not self._stop_requested.is_set():
    if stop_event is not None and stop_event.is_set():break
    task=self.run_once()
    if task is None:self._stop_requested.wait(self._poll_interval_seconds)
  finally:
   with self._lock:self._started=False
 def stop(self):self._stop_requested.set()
class WorkerSupervisor:
 """Restarts a failed worker loop in-process; not an OS process manager."""
 def __init__(self,worker:WorkerLoop,*,max_restarts=5,restart_delay_seconds=1.0):
  if max_restarts<0 or restart_delay_seconds<0:raise ValueError("restart limits and delay must be non-negative")
  self.worker=worker;self.max_restarts=max_restarts;self.restart_delay_seconds=restart_delay_seconds
  self.restart_count=0;self.last_failure=None;self._stop=threading.Event();self._thread=None
 @property
 def alive(self):return self._thread is not None and self._thread.is_alive()
 def start(self):
  if self.alive:return
  self._stop.clear();self._thread=threading.Thread(target=self._supervise,daemon=True,name="instinct-worker-supervisor");self._thread.start()
 def _supervise(self):
  while not self._stop.is_set():
   try:self.worker.run_forever(self._stop);return
   except Exception as exc:
    self.last_failure=f"{type(exc).__name__}: {str(exc)[:500]}"
    if self.restart_count>=self.max_restarts or self._stop.is_set():return
    self.restart_count+=1;self._stop.wait(self.restart_delay_seconds)
 def stop(self,timeout=None):
  self._stop.set();self.worker.stop()
  if self._thread is not None:self._thread.join(timeout)
