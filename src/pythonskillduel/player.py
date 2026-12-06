from __future__ import annotations

import random
from typing import Iterable, Mapping, Optional, Self
from skils import Deck, Skill, chose_skill


class Player:
    START_HP = 20
    START_MP = 1
    START_SKILLS = 4

    MAX_HP = 25
    MAX_MP = 12
    MAX_SKILLS = 9

    def __init__(
        self,
        name: str = "Dummy",
        hp: int = START_HP,
        mp: int = START_MP,
        *,
        skills: Optional[list[Skill]] = None,
        public_skill_slots: Optional[list[bool]] = None,  # 加紧适配v6，迫不得已
    ) -> None:
        self.name: str = name
        self.hp = hp
        self.mp = mp

        if skills is None:
            self.skills = []
            self.append_initial_skills()
        else:
            self.skills = skills

        if public_skill_slots is None:
            self.public_skill_slots = [False] * (len(self.skills))
        else:
            self.public_skill_slots = public_skill_slots

    @property
    def hp(self) -> int:
        return self._hp

    @hp.setter
    def hp(self, value: int):
        self._hp = min(value, self.MAX_HP)

    @property
    def mp(self) -> int:
        return self._mp

    @mp.setter
    def mp(self, value: int):
        self._mp = min(value, self.MAX_MP)

    @property
    def alive(self) -> bool:
        return self.hp > 0

    def __str__(self) -> str:
        return f"{self.name}({self.hp}, {self.mp})[{len(self.skills)}]"

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name!r}, {self.hp}, {self.mp}, {self.skills})"

    def draw_skill(self, count: int = 1, *, exclude: Iterable[Skill] | None = None):
        drawn: list[Skill] = []
        for _ in range(count):
            if len(self.skills) >= self.MAX_SKILLS:
                break

            skill = chose_skill(exclude=exclude)
            self.skills.append(skill)
            drawn.append(skill)
            self.public_skill_slots.append(False)
        return drawn

    def pop_skill(self, index: int = -1) -> Skill: 
        del self.public_skill_slots[index]
        return self.skills.pop(index)

    def append_initial_skills(self):
        deck = list(Skill.all) * 2
        random.shuffle(deck)
        self.skills.extend(deck[: self.START_SKILLS])

    def use_skill(self, skill: Skill):
        assert skill.effect is not None
        return skill.effect(PlayerGroup(self))

    def __rshift__(self, other: Player) -> PlayerGroup:
        return PlayerGroup(self, other)

    def __and__(self, other: Player) -> PlayerGroup:
        return PlayerGroup(None, self, other)

    def __pos__(self) -> PlayerGroup:
        return PlayerGroup(self)

    def __neg__(self) -> PlayerGroup:
        return PlayerGroup(None, self)

    def to_json(self):
        return {
            "hp": self.hp,
            "mp": self.mp,
            "skill_names": [skill.name for skill in self.skills],
            "public_skill_slots": self.public_skill_slots,
        }


class PlayerGroup:
    def __init__(self, leader: Player | None = None, *members: Player) -> None:
        self.leader = leader
        self.members = list(members)

    def __str__(self) -> str:
        match self.leader, self.members:
            case None, []:
                return f"{type(self).__name__}()"
            case None, [member]:
                return f"(-{member.name})"
            case None, members:
                return f"({' & '.join(p.name for p in members)})"
            case leader, []:
                return f"(+{leader.name})"
            case leader, members:
                return f"({leader.name} >> {' & '.join(p.name for p in members)})"
            case _:
                assert False

    def __lshift__(self, other: Player) -> Self:
        self.leader = other
        return self

    def __and__(self, other: Player) -> Self:
        self.members.append(other)
        return self

    def __invert__(self):
        return random.choice(self.members)

    def __neg__(self):
        return self.members.pop()

    def __iter__(self):
        yield from self.members

    def use_skill(self, skill: Skill):
        assert skill.effect is not None
        return skill.effect(self)


if __name__ == "__main__":
    p1 = Player("p1")
    p2 = Player("p2")
    p3 = Player("p3")
    print(p1)
    print(p2)

    print()
    print([skill.name for skill in p1.skills])
    while p1.skills:
        print(p1.skills[-1])
        (p1 >> p2).use_skill(p1.skills.pop())
        print(p1)
        print(p2)

    print()
    p2.hp += 100
    p2.mp += 100
    print(p2)

    print()
    p2.use_skill(Deck.supply)
    print(p2)
    p2.use_skill(Deck.supply)
    print(p2)

    print()
    print(PlayerGroup())
    print((-p1))
    print((p1 & p2))
    print((+p1))
    print((p1 >> p2))
    print((p1 >> p2 & p3))
