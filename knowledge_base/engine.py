"""
The rule engine: the "thinking" part of the Knowledge Base.

How it works, in four ideas:

1. A FACT is a tuple, e.g. ("cpu_avg_14d", "vm-1", 2.3)
   means "vm-1 used 2.3% CPU on average over 14 days".

2. A RULE says: IF these facts are known (and an optional test passes)
   THEN add new facts. Words starting with "?" are blanks the engine fills in.
   Example: IF ("cpu_avg_14d", "?vm", "?cpu") and cpu < 5
            THEN ("idle_resource", "?vm")

3. A rule can also say UNLESS: "only if this fact is NOT known".
   Example: a disk is orphaned UNLESS it is attached to something.

4. Rules run in LAYERS (0, 1, 2, 3). A layer keeps running until it adds
   nothing new, then the next layer starts. So when an UNLESS rule checks
   "is this fact missing?", the earlier layers are already finished and
   the answer is final.

Every new fact remembers which rule made it and from which facts,
so the engine can explain any answer.
"""
from dataclasses import dataclass, field
from typing import Callable, Optional


@dataclass
class Rule:
    name: str                       # short name, shown in explanations
    when: list                      # IF: facts that must be known
    then: list                      # THEN: facts to add
    test: Optional[Callable] = None # optional check on the filled-in blanks
    test_text: str = ""             # the check in words, for explanations
    unless: list = field(default_factory=list)  # facts that must NOT be known
    layer: int = 0                  # which layer the rule runs in
    description: str = ""


def is_blank(word):
    """Blanks (variables) start with '?', e.g. '?vm'."""
    return isinstance(word, str) and word.startswith("?")


def match(pattern, fact, filled):
    """
    Can this pattern match this fact?
    `filled` holds blanks already filled in. Returns the updated blanks,
    or None if the pattern does not match.
    """
    if len(pattern) != len(fact):
        return None
    filled = dict(filled)
    for p, f in zip(pattern, fact):
        if is_blank(p):
            if p in filled and filled[p] != f:
                return None          # blank already has a different value
            filled[p] = f
        elif p != f:
            return None              # fixed word does not match
    return filled


def fill_in(pattern, filled):
    """Replace the blanks in a pattern with their values."""
    return tuple(filled.get(w, w) if is_blank(w) else w for w in pattern)


class KnowledgeBase:
    def __init__(self):
        self.all_facts = set()
        self.rules = []
        self.why = {}        # fact -> (where it came from, facts used)
        # Two look-up tables so we don't scan every fact each time:
        self.by_name = {}    # "cpu_avg_14d"           -> facts
        self.by_first = {}   # ("cpu_avg_14d", "vm-1") -> facts

    # ---------- adding facts ----------
    def _store(self, fact, source, used):
        if fact in self.all_facts:
            return False
        self.all_facts.add(fact)
        self.by_name.setdefault(fact[0], set()).add(fact)
        if len(fact) > 1:
            self.by_first.setdefault((fact[0], fact[1]), set()).add(fact)
        self.why[fact] = (source, used)
        return True

    def tell(self, *fact, source="given"):
        """Add a fact we were told (not worked out)."""
        return self._store(tuple(fact), source, None)

    # ---------- asking ----------
    def facts(self, name=None):
        """All facts, or only the facts with this name."""
        if name is None:
            return set(self.all_facts)
        return set(self.by_name.get(name, ()))

    def __contains__(self, fact):
        return tuple(fact) in self.all_facts

    def _possible(self, pattern, filled):
        """Facts that could match the pattern (uses the look-up tables)."""
        first = fill_in(pattern[:2], filled)
        if len(first) > 1 and not is_blank(first[1]):
            return self.by_first.get((first[0], first[1]), ())
        return self.by_name.get(pattern[0], ())

    def ask(self, *patterns, filled=None):
        """
        Find every way to fill the blanks so that all patterns are known facts.
        Returns a list of (filled blanks, facts used).
        """
        answers = [(dict(filled or {}), [])]
        for pattern in patterns:
            next_answers = []
            for blanks, used in answers:
                for fact in list(self._possible(pattern, blanks)):
                    new = match(pattern, fact, blanks)
                    if new is not None:
                        next_answers.append((new, used + [fact]))
            answers = next_answers
        return answers

    # ---------- reasoning ----------
    def add_rules(self, rules):
        self.rules.extend(rules)

    def forward_chain(self):
        """Run the rules, layer by layer, until no new facts appear."""
        for layer in sorted({r.layer for r in self.rules}):
            rules = [r for r in self.rules if r.layer == layer]
            something_new = True
            while something_new:
                something_new = False
                for rule in rules:
                    for blanks, used in self.ask(*rule.when):
                        if rule.test and not rule.test(blanks):
                            continue
                        if any(self.ask(p, filled=blanks) for p in rule.unless):
                            continue
                        for new_fact in rule.then:
                            if self._store(fill_in(new_fact, blanks), rule, used):
                                something_new = True

    # ---------- explaining ----------
    def explain(self, fact, depth=0):
        """Show how a fact was worked out, as an indented list of lines."""
        fact = tuple(fact)
        pad = "  " * depth
        if fact not in self.all_facts:
            return [f"{pad}{show(fact)}  (not known)"]
        source, used = self.why[fact]
        if not isinstance(source, Rule):
            return [f"{pad}{show(fact)}  [fact from {source}]"]
        line = f"{pad}{show(fact)}  [rule: {source.name}"
        if source.test_text:
            line += f"; test: {source.test_text}"
        if source.unless:
            line += "; no contrary fact found"
        lines = [line + "]"]
        for f in used:
            lines += self.explain(f, depth + 1)
        return lines


def show(fact):
    """("cpu_avg_14d", "vm-1", 2.3) -> 'cpu_avg_14d(vm-1, 2.3)'"""
    return f"{fact[0]}({', '.join(str(a) for a in fact[1:])})"
