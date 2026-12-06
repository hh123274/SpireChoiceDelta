"""Cooperative cancellation and latest-only stdin work, independent of inference."""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Condition,Event


class Cancelled(Exception):
    """Not a ValueError: partial-outcome handlers must never swallow cancellation."""


_check=ContextVar('preview_cancel_check',default=None)


def check_cancelled():
    check=_check.get()
    if check is not None:check()


@contextmanager
def cancellation_scope(check=None):
    token=_check.set(check)
    try:
        check_cancelled()
        yield
    finally:_check.reset(token)


class Job:
    def __init__(self,request):self.request=request;self.cancelled=Event()
    def check(self):
        if self.cancelled.is_set():raise Cancelled('preview superseded')


class LatestJobs:
    """Reader publishes jobs; one executor takes them and writes their replies.

    Replaced jobs that have not started have no reply. A taken job always gets
    one reply, including cancellation, before the executor takes the newest job.
    """
    def __init__(self):
        self.condition=Condition();self.current=None;self.pending=None;self.closed=False

    def submit(self,request):
        with self.condition:
            if self.closed:return
            if request.get('op')=='cancel':
                serial=request.get('serial')
                if self.current is not None and self.current.request.get('serial')==serial:self.current.cancelled.set()
                if self.pending is not None and self.pending.request.get('serial')==serial:
                    self.pending.cancelled.set();self.pending=None
            else:
                if self.current is not None:self.current.cancelled.set()
                if self.pending is not None:self.pending.cancelled.set()
                self.pending=Job(request)
            self.condition.notify_all()

    def take(self):
        with self.condition:
            while self.pending is None and not self.closed:self.condition.wait()
            if self.pending is None:return None
            self.current,self.pending=self.pending,None
            return self.current

    def finish(self,job):
        with self.condition:
            if self.current is job:self.current=None

    def close(self):
        # EOF drains the latest submitted job. Explicit cancel is the command
        # to stop work; closing stdin after a test request must not discard it.
        with self.condition:self.closed=True;self.condition.notify_all()
