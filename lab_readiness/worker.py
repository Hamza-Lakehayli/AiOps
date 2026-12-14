"""Discrete-event FIFO. A stopped lane can finish but cannot claim again."""

from collections import deque
from heapq import heappop, heappush

from lab9.sandbox import task
from .workloads import DEADLINE


class Queue:
    def __init__(self):
        self.waiting = deque()
        self.running = []
        self.receipts = []
        self.reserve_done = 0
        self.arrivals = self.completed = 0
        self.late = False
        self.active = False

    def claim(self,now):
        busy = {lane for _,lane,_ in self.running}
        for lane in range(2 if self.active else 1):
            if lane not in busy and self.waiting:
                heappush(self.running,(now+1,lane,self.waiting.popleft()))

    def advance(self,now,arrivals):
        # The caller releases only offers made up to this observation.
        for job in arrivals:
            if job.at>now:
                raise ValueError("future offer")
            self.finish(job.at)
            self.arrivals += 1
            self.waiting.append(job)
            self.claim(job.at)
        self.finish(now)

    def finish(self,now):
        while self.running and self.running[0][0]<=now:
            at,lane,job = heappop(self.running)
            self.completed += 1
            self.reserve_done += lane
            self.late |= at-job.at>DEADLINE
            self.receipts.append((job.key,at,task(job.key)))
            self.claim(at)

    def window(self,now):
        point = dict(depth=len(self.waiting),age=now-self.waiting[0].at if self.waiting else 0,
                     arrivals=self.arrivals,completed=self.completed,reserve_done=self.reserve_done,late=self.late)
        self.arrivals = self.completed = 0
        return point
