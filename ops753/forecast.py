"""Development-only median regression comparator and cross-horizon context."""

from ops752.forecast import COOLDOWN


def cell(estimate):
    return f'{int(estimate["age_s"]//10)}:{int(estimate["slope"]*10)}'


class Empirical:
    def __init__(self, model):
        self.model = model
        self.pending = None
        self.last = -COOLDOWN

    def step(self, short, tick):
        estimate = short["forecast"]
        entry = None
        if short["usable"] and estimate and estimate["eta_s"] is not None:
            entry = self.model.get(cell(estimate))
        published = short["published"]
        eta = entry["eta_s"]-(published-tick) if entry else None
        band = None
        if eta is not None:
            band = "near" if 90 <= eta <= 150 else "imminent" if 0 < eta <= 45 else None
        fire = bool(band and band == self.pending and published-self.last >= COOLDOWN)
        self.pending = band
        if fire:
            self.last = published
        return dict(eta_s=eta, band=band, warning=fire, published=published,
                    support=entry["n"] if entry else 0, authority=False)


class Outlook:
    """Link countdowns for display only. Scores and cooldowns stay independent."""
    def __init__(self):
        self.early_until = self.short_until = 0
        self.band = None

    def step(self, sample):
        short, early = sample["short"], sample["early"]
        now = sample["published"]
        if sample["stale"]:
            return None
        if early and early["warning"]:
            self.early_until = early["published"]+600
        if short["event"]:
            self.band = short["band"]
            self.short_until = short["published"]+(60 if self.band == "imminent" else 180)
        if sample["indicators"]["fulfilment_delay"]["episode"] is not None:
            self.early_until = self.short_until = 0
        if now >= max(self.early_until, self.short_until):
            return None
        return dict(urgency=self.band if now < self.short_until else "early",
                    long_context=now < self.early_until, authority=False)
