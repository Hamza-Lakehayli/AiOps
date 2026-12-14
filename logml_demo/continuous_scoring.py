"""Historical, cohort-only scoring. The label observer never supplies an input."""

from collections import Counter,defaultdict,deque
from hashlib import sha256
from statistics import median

from logml.windows import HORIZON,LEVELS,WINDOW,assign_split,included,json_rows
from .scoring import RuleScorer


def chain(previous,value):
    return sha256(bytes.fromhex(previous)+value.encode()).hexdigest()


class Cohort:
    def __init__(self,source,threshold,percent=5):
        self.start,self.end = source["visible_start_epoch"],source["visible_end_epoch_exclusive"]
        self.threshold,self.percent = threshold,percent
        self.nodes = set()
        self.selected = set()
        self.windows = defaultdict(deque)
        self.cooldown = {}
        self.digests = {}
        self.total = self.scored_logs = self.decisions = self.ticks = self.tail = 0
        self.last_key = self.last_tick = self.watermark = None
        self.digest = ""
        self.finished = False

    def push(self,event):
        node,t = event["location"],event["ts"]
        self.last_key = (t,event["event_id"])
        self.total += 1
        self.digest = chain(self.digest,event["event_id"])
        self.tail += t>=self.end-self.end%60
        if node not in self.nodes:
            self.nodes.add(node)
            if included(node,self.percent):
                self.selected.add(node)
        if node in self.selected:
            self.scored_logs += 1
            self.windows[node].append((t,int(event["level"] in LEVELS)))

    def tick(self,t):
        self.ticks += 1
        self.last_tick = t
        eligible = assign_split(t,{"test":(self.start,self.end)})=="test"
        for node in list(self.windows):
            window = self.windows[node]
            while window and window[0][0]<t-WINDOW:
                window.popleft()
            if not window:
                del self.windows[node]
            elif eligible:
                score = sum(value for _,value in window)
                self.decisions += 1
                self.digests[node] = chain(self.digests.get(node,""),f"{t}:{len(window)}:{score}")
                warn = score>=self.threshold and t>=self.cooldown.get(node,0)
                if warn:
                    self.cooldown[node] = t+300
                yield node,score,warn


class Observer:
    """Reveal episode onsets only after the corresponding clock has arrived."""
    def __init__(self,source,episodes):
        self.burst = source["visible_start_epoch"]+8*86400
        self.events = sorted((start,node) for node,start,*_ in episodes)
        self.index = 0
        self.recent = defaultdict(deque)
        self.counts = [Counter(),Counter()]
        self.leads = [[],[]]

    def group(self,t):
        return int(self.burst<=t<self.burst+86400)

    def observe(self,t,decisions):
        for node,score,warn in decisions:
            stats = self.counts[self.group(t)]
            stats["decisions"] += 1
            stats["warnings"] += int(warn)
            self.recent[node].append([t,warn])
        while self.index<len(self.events) and self.events[self.index][0]<=t:
            start,node = self.events[self.index]
            self.index += 1
            group = self.group(start)
            stats = self.counts[group]
            stats["episodes"] += 1
            possible = [d for d in self.recent.get(node,()) if 60<=start-d[0]<HORIZON]
            stats["covered"] += bool(possible)
            warnings = [d for d in possible if d[1]]
            if warnings:
                stats["hits"] += 1
                self.counts[self.group(warnings[0][0])]["useful"] += 1
                self.leads[group].append(start-warnings[0][0])
                stats["duplicates"] += len(warnings)-1
                for d in warnings:
                    d[1] = False
        for node in list(self.recent):
            q = self.recent[node]
            while q and t-q[0][0]>=HORIZON:
                q.popleft()
            if not q:
                del self.recent[node]

    def metrics(self):
        def row(stats,leads):
            def ratio(n,d):
                return round(n/d,6) if d else None
            return dict(**stats,recall=ratio(stats["hits"],stats["episodes"]),
                        covered_recall=ratio(stats["hits"],stats["covered"]),
                        nonuseful_per_location_day=ratio((stats["warnings"]-stats["useful"])*1440,stats["decisions"]),
                        median_lead_s=median(leads) if leads else None)
        return dict(overall=row(self.counts[0]+self.counts[1],sum(self.leads,[])),
                    burst=row(self.counts[1],self.leads[1]),outside=row(self.counts[0],self.leads[0]))


class ContinuousScorer:
    def __init__(self,source,threshold,episodes,percent=5):
        self.cohort = Cohort(source,threshold,percent)
        self.observer = Observer(source,episodes)

    @classmethod
    def load(cls,root,source):
        threshold = RuleScorer.load(root).thresholds["rule"]
        return cls(source,threshold,json_rows(root/"episodes.test.jsonl"))

    def accept(self,envelope):
        t,kind = envelope["ts"],envelope["kind"]
        c = self.cohort
        if kind=="log":
            c.push(dict(envelope["event"],ts=t))
        elif kind=="tick":
            self.observer.observe(t,c.tick(t))
        else:
            self.observer.observe(t,[])
            c.finished = True
        c.watermark = t

    def summary(self):
        c = self.cohort
        return dict(logs=c.total,locations=len(c.nodes),digest=c.digest,tail=c.tail,
                    cohort_logs=c.scored_logs,cohort_locations=len(c.selected),ticks=c.ticks,
                    decisions=c.decisions,watermark=c.watermark,finished=c.finished,quality=self.observer.metrics())
