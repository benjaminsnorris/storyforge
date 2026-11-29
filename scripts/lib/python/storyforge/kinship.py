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

`kinships(statement, index)` reads the kinship a statement states, in a few
plain shapes only, each naming two people the registries name exactly
(`ledger.name_index`; a shared name is never read):

- "<A>'s <kin>[,] [is|was] [named|called] <P>"  ("Haddon's wife, Lenna")
- "<P>[,] [is|was] [a|an|the] <A>'s <kin>"       ("Lenna is Haddon's wife")
- "<A> has|had a|an|one <kin>[,] [named|called] <P>"
                                                ("Haddon has a daughter named Lenna")
- "<P> is|was the|a|an <kin> of <A>"             ("Lenna is the wife of Haddon")

with a few plain words allowed before the kin word (late, only, eldest,
younger, ex, former...). Step-, half-, foster and in-law kin, plurals and
pronouns ("his daughter") are not read: a statement in any other shape
states no kinship here, and nothing is compared for it.

Two kinships of the same two people disagree when they put them in
different relations: spouses, parent and child (which way round counts),
siblings, grandparent and grandchild, aunt or uncle and niece or nephew,
cousins. Gender is not compared ("son" for "daughter" is the same relation,
a pronoun question).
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

#: plain words allowed before a kin word ("Haddon's late wife"); any other
#: word there (step, half, foster, god...) makes it no kinship read here
_BEFORE = (r'(?:(?:late|only|eldest|oldest|youngest|elder|older|younger|little|dead|'
           r'beloved|first|second|twin|ex|former) )*')
_KIN = r'(?P<kin>' + '|'.join(sorted(KIN_WORDS, key=len, reverse=True)) + r')(?! in law)'
_S = r"(?:'|’)s"


class Kinship(NamedTuple):
    """`person` is `of`'s `word` (registry ids, normalized); `said` is the
    words that state it, as `_norm` gives them."""
    person: str
    of: str
    word: str
    said: str = ''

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
    end = r'(?!\w)'
    return [re.compile(rf'(?<!\w){a}{_S} {_BEFORE}{_KIN},? (?:(?:is|was) )?'
                       rf'(?:(?:named|called) )?{p}{end}'),
            re.compile(rf'(?<!\w){p},? (?:(?:is|was) )?(?:(?:a|an|the) )?{a}{_S} '
                       rf'{_BEFORE}{_KIN}{end}'),
            re.compile(rf'(?<!\w){a} (?:has|had) (?:a|an|one) {_BEFORE}{_KIN},? '
                       rf'(?:(?:named|called) )?{p}{end}'),
            re.compile(rf'(?<!\w){p} (?:is|was) (?:the|a|an) {_BEFORE}{_KIN} of {a}{end}')]


class Reader:
    """Reads kinships against one registry `name_index` (built once)."""

    def __init__(self, index: dict[str, set[str]]):
        self.index = index
        phrases = sorted(index, key=len, reverse=True)
        self.patterns = (_patterns('|'.join(re.escape(x) for x in phrases))
                         if phrases else [])

    def kinships(self, statement: str) -> list[Kinship]:
        """The kinships `statement` states (see the module docstring), once
        each; a name the registries give several people, or none, is never
        read, and neither is a person said to be their own kin."""
        text = ledger._norm(statement)
        out: list[Kinship] = []
        for pattern in self.patterns:
            for m in pattern.finditer(text):
                person = ledger.named_by(m.group('p'), self.index)
                of = ledger.named_by(m.group('a'), self.index)
                if len(person) != 1 or len(of) != 1 or person == of:
                    continue
                k = Kinship(next(iter(person)), next(iter(of)), m.group('kin'), m.group(0))
                if k[:3] not in [o[:3] for o in out]:
                    out.append(k)
        return out


#: The fact types whose statements are read for kinship: a knowledge fact
#: states what someone knows or believes, which may be wrong
TYPES = ('relationship', 'trait')


class Conflict(NamedTuple):
    """A new fact's kinship that the binding facts `against` (their rows)
    give otherwise."""
    kinship: Kinship
    against: list[dict[str, str]]

    def why(self) -> str:
        said = '; '.join(f'{r["id"]}: "{r.get("statement", "")}"' for r in self.against)
        return (f'"{self.kinship.said}" makes {self.kinship.person} {self.kinship.of}\'s '
                f'{self.kinship.word}; the ledger gives them another relation: {said}')


def conflicts(row: dict[str, str], established: list[dict[str, str]],
              reader: Reader) -> list[Conflict]:
    """Each kinship `row` states (a relationship or trait fact) that the
    `established` facts (binding relationship and trait facts) give
    otherwise: they state a kinship of the same two people, and none of
    theirs is the same relation (`Kinship.relation`)."""
    if row.get('type') not in TYPES:
        return []
    out = []
    for k in reader.kinships(row.get('statement', '')):
        known = []
        for r in established:
            if r.get('type') not in TYPES or r.get('status') != 'binding':
                continue
            rels = [rel for e in reader.kinships(r.get('statement', ''))
                    if (rel := e.relation(k.person, k.of)) is not None]
            if rels:
                known.append((r, rels))
        mine = k.relation(k.person, k.of)
        if known and not any(mine in rels for _, rels in known):
            out.append(Conflict(k, [r for r, _ in known]))
    return out
