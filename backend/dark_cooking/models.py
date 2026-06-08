from dataclasses import dataclass, field
from typing import List, Dict


@dataclass
class Ingredient:
    name: str
    temperature: str = "常温"  # 冷、常温、热、过热
    doneness: str = "生"  # 生、半熟、熟、过熟
    state: str = "整块"  # 整块、切片、泥状、汤状、焦化
    taste: Dict[str, float] = field(default_factory=dict)  # e.g. {'甜':0.5,'咸':0.0}
    texture: Dict[str, float] = field(default_factory=dict)  # e.g. {'脆':0.2,'黏':0.8}
    dangerous: bool = False


@dataclass
class Step:
    action: str  # 切、洗、煮、炒、蒸、冷藏、发酵、捣碎、混合、摆盘
    targets: List[str] = field(default_factory=list)  # ingredient names or 'all'


@dataclass
class Dish:
    ingredients: List[Ingredient]
    steps: List[Step]
    summary: Dict = field(default_factory=dict)


@dataclass
class Guest:
    name: str
    personality: str
    main_ingredients: List[str]
    weird_ingredients: List[str]
    constraints: List[str] = field(default_factory=list)
