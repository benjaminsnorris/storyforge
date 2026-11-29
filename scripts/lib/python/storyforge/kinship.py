"""Kinship a fact states, read by code, and a new fact's kinship that the
facts in force give otherwise (#794).

E8's re-record (#791), `governor-014`: the redraft wrote "A father who did
what needed doing." of Haddon, whose wife is Lenna; the open checker missed
it, and extraction committed "Haddon has a daughter named Lenna" as binding,
so later scenes would be checked against the error. Extraction is never
shown who is related to whom (its prompt has the facts in force for the
scene, and that tree had no relationship facts at all), so it can't be
asked to keep a kinship straight; code can compare a new fact's kinship
with the facts in force that state one.

`Reader(index).kinships(statement)` reads the kinship a statement states, in
a few plain shapes only, each naming two people the registries name exactly
(`ledger.name_index`; a shared name is never read):

- "<A>'s <kin>[,] [is|was] [named|called] <P>"  ("Haddon's wife, Lenna")
- "<P>, | [,] is|was [a|an|the] <A>'s <kin>"     ("Lenna is Haddon's wife")
- "<A> has|had a|an|one <kin>[,] [named|called] <P>"
                                                ("Haddon has a daughter named Lenna")
- "<P> is|was the|a|an <kin> of <A>"             ("Lenna is the wife of Haddon")

with a few plain words allowed before the kin word (late, only, eldest,
younger, ex, former...). Step-, half-, foster and in-law kin, plurals and
pronouns ("his daughter") are not read: a statement in any other shape
states no kinship here, and nothing is compared for it.

Two kinships of the same two people disagree when they put them in
different relations that can't both hold: spouses, parent and child (which
way round counts), siblings, grandparent and grandchild, aunt or uncle and
niece or nephew, cousins; a cousin who is also a spouse is the one pair
that can (`both_hold`). Gender is not compared ("son" for "daughter" is the
same relation, a pronoun question).

A name in a possessive chain or after "of" is not read as a side
(#794's review CR-1: "Haddon's wife is Lenna's mother", "Orrin is Haddon's
son's tutor", "Lenna is the wife of Haddon's brother", "The mother of Lenna
is Haddon's wife" state no kinship of Lenna and Haddon), and an appositive
needs its comma ("Mira told Lenna Haddon's daughter was alive" states
none).
"""

from __future__ import annotations

import re
from typing import NamedTuple

from storyforge import ledger

#: kin word → (relation, role): the relation it puts the person in to the
#: other, and which side of it they are on ('' for a symmetric one)
KIN_WORDS = {
    'father': ('parent', 'parent'), 'mother': ('parent', 'parent'),
    'parent': ('parent', 'parent'),
    'son': ('parent', 'child'), 'daughter': ('parent', 'child'), 'child': ('parent', 'child'),
    'wife': ('spouse', ''), 'husband': ('spouse', ''), 'spouse': ('spouse', ''),
    'widow': ('spouse', ''), 'widower': ('spouse', ''),
    'brother': ('sibling', ''), 'sister': ('sibling', ''), 'sibling': ('sibling', ''),
    'grandfather': ('grandparent', 'elder'), 'grandmother': ('grandparent', 'elder'),
    'grandparent': ('grandparent', 'elder'),
    'grandson': ('grandparent', 'younger'), 'granddaughter': ('grandparent', 'younger'),
    'grandchild': ('grandparent', 'younger'),
    'uncle': ('avuncular', 'elder'), 'aunt': ('avuncular', 'elder'),
    'nephew': ('avuncular', 'younger'), 'niece': ('avuncular', 'younger'),
    'cousin': ('cousin', ''),
}
_INVERSE_ROLE = {'parent': 'child', 'child': 'parent', 'elder': 'younger', 'younger': 'elder',
                 '': ''}

#: Two relations of the same two people that can both hold (a cousin
#: married); any other two different relations can't (#794's review SF-3)
_BOTH_HOLD = ({('spouse', ''), ('cousin', '')},)

#: plain words allowed before a kin word ("Haddon's late wife"); any other
#: word there (step, half, foster, god...) makes it no kinship read here
_BEFORE = (r'(?:(?:late|only|eldest|oldest|youngest|elder|older|younger|little|dead|'
           r'beloved|first|second|twin|ex|former) )*')
#: #794's review CR-1: a name or kin word ends where no word or apostrophe
#: follows ("Haddon's son's tutor", "Lenna's mother")
_END = r"(?![\w'’])"
_KIN = (r'(?P<kin>' + '|'.join(sorted(KIN_WORDS, key=len, reverse=True)) + r')(?! in law)'
        + _END)
_S = r"(?:'|’)s"
#: #794's review CR-1: the first name of a shape is no one's kin when it is
#: itself someone's ("the mother of Lenna", "Mira's Lenna") or follows a word
_START = r"(?<![\w'’])(?<!of )(?<!'s )(?<!’s )"


def both_hold(one: tuple[str, str], other: tuple[str, str]) -> bool:
    """Whether two relations of the same two people, each (relation, role)
    of one to the other, can both hold: the same, or a pair in `_BOTH_HOLD`."""
    return one == other or {one, other} in _BOTH_HOLD


class Kinship(NamedTuple):
    """`person` is `of`'s `word` (registry ids, normalized). `said` is the
    words of the statement that state it, `person_name` and `of_name` the
    names it gives them, as the statement has them."""
    person: str
    of: str
    word: str
    said: str = ''
    person_name: str = ''
    of_name: str = ''

    def relation(self, person: str, of: str) -> tuple[str, str] | None:
        """(relation, role) of `person` to `of`, when this kinship is of
        those two (either way round), else None."""
        rel, role = KIN_WORDS[self.word]
        if (self.person, self.of) == (person, of):
            return rel, role
        if (self.person, self.of) == (of, person):
            return rel, _INVERSE_ROLE[role]
        return None


def _patterns(names: str) -> list[re.Pattern]:
    a, p = f'(?P<a>{names})', f'(?P<p>{names})'
    return [re.compile(rf'{_START}{a}{_S} {_BEFORE}{_KIN},? (?:(?:is|was) )?'
                       rf'(?:(?:named|called) )?{p}{_END}'),
            # an appositive needs its comma: "Lenna, Haddon's wife"
            re.compile(rf'{_START}{p}(?:, |,? (?:is|was) )(?:(?:a|an|the) )?{a}{_S} '
                       rf'{_BEFORE}{_KIN}'),
            re.compile(rf'{_START}{a} (?:has|had) (?:a|an|one) {_BEFORE}{_KIN},? '
                       rf'(?:(?:named|called) )?{p}{_END}'),
            re.compile(rf'{_START}{p} (?:is|was) (?:the|a|an) {_BEFORE}{_KIN} of {a}{_END}')]


def _original(statement: str, normalized: str) -> str:
    """The words of `statement` that `ledger._norm` made `normalized` (case,
    hyphens and spacing as the statement has them); `normalized` when they
    can't be found."""
    words = [re.escape(w) for w in normalized.split()]
    m = re.search(r'[\s-]+'.join(words), statement, re.IGNORECASE) if words else None
    return m.group(0) if m else normalized


class Reader:
    """Reads kinships against one registry `name_index` (built once).
    `people`: whether the index names anyone (none: nothing can be read,
    which the caller says)."""

    def __init__(self, index: dict[str, set[str]]):
        self.index = index
        phrases = sorted(index, key=len, reverse=True)
        self.people = bool(phrases)
        self.patterns = (_patterns('|'.join(re.escape(x) for x in phrases))
                         if phrases else [])

    def kinships(self, statement: str, shared: list[str] | None = None) -> list[Kinship]:
        """The kinships `statement` states (see the module docstring), once
        each; a name the registries give several people, or none, is never
        read (with `shared`, the words of each shape left unread for a
        shared name are appended to it), and neither is a person said to be
        their own kin."""
        text = ledger._norm(statement)
        out: list[Kinship] = []
        for pattern in self.patterns:
            for m in pattern.finditer(text):
                person = ledger.named_by(m.group('p'), self.index)
                of = ledger.named_by(m.group('a'), self.index)
                if len(person) > 1 or len(of) > 1:
                    if shared is not None:
                        shared.append(_original(statement, m.group(0)))
                    continue
                if len(person) != 1 or len(of) != 1 or person == of:
                    continue
                k = Kinship(next(iter(person)), next(iter(of)), m.group('kin'),
                            _original(statement, m.group(0)),
                            _original(statement, m.group('p')),
                            _original(statement, m.group('a')))
                if k[:3] not in [o[:3] for o in out]:
                    out.append(k)
        return out


#: The fact types whose statements are read for kinship: a knowledge fact
#: states what someone knows or believes, which may be wrong
TYPES = ('relationship', 'trait')


class Conflict(NamedTuple):
    """A fact's kinship that the rows `against` give a relation that can't
    also hold (`both_hold`). `split`: pairs of the rows stating a kinship of
    the same two people whose relations can't both hold: the ledger
    disagrees with itself (#794's review SF-3)."""
    kinship: Kinship
    against: list[dict[str, str]]
    split: list[tuple[dict[str, str], dict[str, str]]] = []

    def why(self) -> str:
        k = self.kinship
        said = '; '.join(f'{r["id"]}: "{r.get("statement", "")}"' for r in self.against)
        return (f'"{k.said}" makes {k.person_name} {k.of_name}\'s {k.word}; '
                f'{said} gives them another relation')


def conflicts(row: dict[str, str], others: list[dict[str, str]],
              reader: Reader) -> list[Conflict]:
    """Each kinship `row` states (a relationship or trait fact) that one of
    `others` (the caller chooses which; `row` itself and other types are
    passed over) gives a relation of the same two people that can't also
    hold (`both_hold`): a cousin who is also a wife agrees, a wife who is
    also a daughter doesn't."""
    if row.get('type') not in TYPES:
        return []
    out = []
    for k in reader.kinships(row.get('statement', '')):
        mine = k.relation(k.person, k.of)
        known = []
        for r in others:
            if r is row or r.get('type') not in TYPES:
                continue
            rels = [rel for e in reader.kinships(r.get('statement', ''))
                    if (rel := e.relation(k.person, k.of)) is not None]
            if rels:
                known.append((r, rels))
        against = [r for r, rels in known if any(not both_hold(mine, rel) for rel in rels)]
        if against:
            split = [(r1, r2) for i, (r1, rels1) in enumerate(known)
                     for r2, rels2 in known[i + 1:]
                     if any(not both_hold(x, y) for x in rels1 for y in rels2)]
            out.append(Conflict(k, against, split))
    return out
