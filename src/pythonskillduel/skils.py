from functools import wraps
import random
from dataclasses import field, dataclass
from typing import TYPE_CHECKING, Callable, ClassVar, Iterable, Self, TypeAlias


if TYPE_CHECKING:
    # 仅在类型检查时导入否则会循环导入
    from player import Player, PlayerGroup

    class _LeaderRequiredPlayerGroup(PlayerGroup):
        leader: Player

    _ActionCost: TypeAlias = int

    _SkillEffect: TypeAlias = Callable[[PlayerGroup], _ActionCost]
    _LeaderRequiredEffect: TypeAlias = Callable[[_LeaderRequiredPlayerGroup], _ActionCost]


@dataclass(order=True)  # 为了使all可以排序以消除set带来的不确定性
class Skill:
    """请注意effect是in place操作，会直接改变你传入的对象引用"""

    name: str
    description: str
    effect: _SkillEffect | None = field(default=None, compare=False)

    all: ClassVar[set[Self]] = set()

    def register(self):
        self.all.add(self)

    def __str__(self) -> str:
        return f"{self.name} ({self.description})"

    def __hash__(self) -> int:
        return id(self)  # hash((self.name, self.description))

    def __eq__(self, value: object) -> bool:
        if isinstance(value, Skill):
            return (self.name, self.description) == (value.name, value.description)
        return NotImplemented

    def __call__(self, effect: _SkillEffect) -> Self:
        """提供装饰器注册方式以方便类型注解，会隐式注册到`Skill.all`"""
        self.effect = effect
        if effect.__doc__ is not None:
            self.description = effect.__doc__

        self.register()
        return self


def leader_required(func: _LeaderRequiredEffect) -> _SkillEffect:
    @wraps(func)
    def wrapper(playergroup: PlayerGroup):
        if playergroup.leader is None:
            return 0
        return func(playergroup)  # pyright: ignore[reportArgumentType]

    return wrapper


class Deck:
    @staticmethod
    @Skill("⚔️ 攻击", "造成等同于当前 MP 的伤害")
    @leader_required
    def attack(playergroup: _LeaderRequiredPlayerGroup):
        (~playergroup).hp -= playergroup.leader.mp
        return 1

    @staticmethod
    @Skill("💥 重击", "造成 MP+3 伤害 (消耗 2 MP)")
    @leader_required
    def smack(playergroup: _LeaderRequiredPlayerGroup):
        (~playergroup).hp -= playergroup.leader.mp + 3
        playergroup.leader.mp -= 2
        return 1

    @staticmethod
    @Skill("⚡ 冲击", "固定造成 5 点伤害")
    @leader_required
    def charge(playergroup: _LeaderRequiredPlayerGroup):
        (~playergroup).hp -= 5
        return 1

    @staticmethod
    @Skill("📜 计划", "MP +3 (上限 12)")
    @leader_required
    def plan(playergroup: _LeaderRequiredPlayerGroup):
        playergroup.leader.mp += 3
        return 1

    @staticmethod
    @Skill("💚 治疗", "回复 MP÷2+2 点 HP")
    @leader_required
    def heal(playergroup: _LeaderRequiredPlayerGroup):
        heal = (playergroup.leader.mp // 2) + 2
        playergroup.leader.hp += heal
        return 1

    @staticmethod
    @Skill("💣 爆破", "造成 MP÷2 伤害并等量回血")
    @leader_required
    def explode(playergroup: _LeaderRequiredPlayerGroup):
        dmg = max(1, playergroup.leader.mp // 2)
        playergroup.leader.hp += dmg
        (~playergroup).hp -= dmg
        return 1

    @staticmethod
    @Skill("🌀 掠夺", "偷取对手 1 点 MP")
    @leader_required
    def steal(playergroup: _LeaderRequiredPlayerGroup):
        target = ~playergroup
        stolen = min(1, target.mp)
        target.mp -= stolen
        playergroup.leader.mp += stolen
        return 1

    @staticmethod
    @Skill("🎁 补给", "随机抽 2 个其他技能 (不耗次数)")
    @leader_required
    def supply(playergroup: _LeaderRequiredPlayerGroup):
        playergroup.leader.draw_skill(2)
        return 0

    @staticmethod
    @Skill("👁️ 侦察", "造成 2 伤并窥破对手 2 张手牌 (不耗次数)")
    def spy(playergroup: PlayerGroup):
        target = ~playergroup
        target.hp -= 2
        hidden_skill_indices = [index for index, slot in enumerate(target.public_skill_slots) if not slot]
        reveal_cnt = min(2, len(hidden_skill_indices))
        for idx in random.sample(hidden_skill_indices, reveal_cnt):
            target.public_skill_slots[idx] = True
        return 0


def chose_skill(*, exclude: Iterable[Skill] | None = None) -> Skill:
    return random.choice(list(Skill.all - set(exclude if exclude is not None else [])))


if __name__ == "__main__":
    print(*Skill.all, sep="\n")
    print()
    print(Deck.attack in Skill.all)
    print()
    print(
        chose_skill(
            exclude=[
                Deck.attack,
                Deck.charge,
                Deck.explode,
                Deck.heal,
                Deck.plan,
                Deck.smack,
                Deck.spy,
                Deck.steal
            ]
        )
    )
