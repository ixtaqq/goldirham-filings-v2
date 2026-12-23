"""Companies covered at launch. CIKs are checked against EDGAR by `filings doctor`."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Company:
    ticker: str
    name: str
    cik: int
    # Names a question may use. Matched as whole words; case matters for those that are
    # also ordinary words ("Meta", "Intel").
    aliases: tuple[str, ...]
    # Names of a part that only this company has. "AWS revenue" is a question about Amazon, but
    # Amazon's revenue isn't the answer.
    parts: tuple[str, ...] = ()

    @property
    def names(self) -> tuple[str, ...]:
        """Everything that shows a question or sentence is about this company."""
        return (*self.aliases, *self.parts, self.ticker)


COMPANIES: tuple[Company, ...] = (
    Company("NVDA", "NVIDIA", 1045810, ("NVIDIA", "Nvidia", "nvidia")),
    Company("AMD", "AMD", 2488, ("AMD", "Advanced Micro Devices", "amd")),
    Company("AVGO", "Broadcom", 1730168, ("Broadcom", "broadcom")),
    Company("MSFT", "Microsoft", 789019, ("Microsoft", "microsoft"), ("Azure",)),
    Company("AMZN", "Amazon", 1018724, ("Amazon", "amazon"), ("AWS",)),
    Company("GOOGL", "Alphabet", 1652044, ("Alphabet", "Google", "google", "GOOG")),
    Company("META", "Meta", 1326801, ("Meta", "Facebook")),
    Company("INTC", "Intel", 50863, ("Intel", "intel")),
    Company("MU", "Micron", 723125, ("Micron", "micron")),
    Company("AMAT", "Applied Materials", 6951, ("Applied Materials", "applied materials")),
    Company("LRCX", "Lam Research", 707549, ("Lam Research", "lam research", "Lam")),
    Company("KLAC", "KLA", 319201, ("KLA", "KLA Corporation")),
)

BY_TICKER = {c.ticker: c for c in COMPANIES}
BY_CIK = {c.cik: c for c in COMPANIES}

# Phrases that name a group of covered companies.
GROUPS: dict[str, tuple[str, ...]] = {
    r"semiconductor[- ]equipment|chip[- ]equipment|equipment makers?": ("AMAT", "LRCX", "KLAC"),
    r"hyperscalers?|cloud (?:providers|companies)": ("MSFT", "AMZN", "GOOGL"),
    r"(?:which|all|each|every)(?: of the)?(?: tracked| covered| these)? (?:companies|company)": (
        tuple(c.ticker for c in COMPANIES)
    ),
}
