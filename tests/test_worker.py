import threading
import pytest
from instinct.core.task_runner import TaskRoute,TaskRunner
from instinct.core.task_store import TaskStore
from instinct.core.worker import WorkerLoop,WorkerSupervisor
from instinct.runtime.security import build_security_runtime
from instinct.adapters.principal_registry import PrincipalAdapterOperation

def setup(tmp_path,poll_interval=0.01):
 db=tmp_path/"worker.sqlite3";runtime=build_security_runtime(db,{"researcher":{"research"}});store=TaskStore(str(db))
 runner=TaskRunner(store,runtime.adapters,runtime.agent_identities)
 runtime.adapters.register(PrincipalAdapterOperation("market","inspect",lambda p:{"seen":p["n"]},False,"research"))
 runner.register_route(TaskRoute("market_research","researcher","market","inspect"))
 return store,WorkerLoop(store,runner,poll_interval_seconds=poll_interval)
def test_worker_claims_and_completes(tmp_path):
 s,w=setup(tmp_path);t=s.enqueue("market_research",{"n":1},"one");w.start();r=w.run_once()
 assert r["id"]==t["id"] and r["status"]=="succeeded" and r["lease_owner"] is None
def test_worker_requires_start(tmp_path):
 _,w=setup(tmp_path)
 with pytest.raises(RuntimeError):w.run_once()
def test_worker_stop_wakes_idle_loop(tmp_path):
 _,w=setup(tmp_path,30);w.start();thread=threading.Thread(target=w.run_forever);thread.start();w.stop();thread.join(1)
 assert not thread.is_alive() and not w.started
def test_worker_health_snapshot(tmp_path):
 _,w=setup(tmp_path);assert w.health["started"] is False;w.start();assert w.health["started"] is True
def test_supervisor_restarts_failed_loop():
 class Flaky:
  def __init__(self):self.calls=0
  def run_forever(self,stop):
   self.calls+=1
   if self.calls==1:raise RuntimeError("transient")
   stop.set()
  def stop(self):pass
 f=Flaky();s=WorkerSupervisor(f,max_restarts=2,restart_delay_seconds=0);s.start();s._thread.join(2)
 assert f.calls==2 and s.restart_count==1 and not s.alive
def test_worker_exception_is_observable_and_lifecycle_resets(tmp_path):
 _,w=setup(tmp_path)
 class Broken:
  def run_next(self,*args):raise RuntimeError("broken")
 w._runner=Broken();w.start()
 with pytest.raises(RuntimeError):w.run_once()
 assert "broken" in w.health["last_error"]
 w.stop();w.run_forever(threading.Event());assert not w.started
