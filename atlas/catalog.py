"""Catalogs: biomes and marker kinds. The only place where they are listed."""
from typing import NamedTuple


class Biome(NamedTuple):
    name: str
    fill: str
    ink: str


OCEAN = 'ocean'

# Dict order is the legend row order.
BIOMES = {
    'meadows': Biome('Meadows', '#b5c78b', '#74894f'),
    'black_forest': Biome('Black Forest', '#50764b', '#345638'),
    'mountains': Biome('Mountains', '#dbe3e4', '#899ba4'),
    'swamp': Biome('Swamp', '#858b5d', '#50583d'),
    'plains': Biome('Plains', '#d9c483', '#a28c47'),
    'mistlands': Biome('Mistlands', '#a7a5b8', '#777589'),
    'ashlands': Biome('Ashlands', '#b17b68', '#743f38'),
    'deep_north': Biome('Deep North', '#e4ebed', '#9baeb9'),
    'unknown': Biome('Unexplored', '#b5b8ac', '#838c80'),
    OCEAN: Biome('Ocean', '#b0cbd2', '#698f9e'),
}
LAND_BIOMES = BIOMES.keys() - {OCEAN}

# Marker kinds by group: kind -> (name, icon). The groups and their order are those of the kind list.
KIND_GROUPS = {
    'Places': {
        'home': ('Base', '🏠'),
        'portal': ('Portal', '🌀'),
        'boss': ('Boss altar', '👑'),
        'spawn': ('Sacrificial Stones', '🪨'),
        'trader': ('Trader', '💰'),
        'dock': ('Dock', '⚓'),
        'outpost': ('Outpost', '🔥'),
        'vegvisir': ('Vegvisir', '🧭'),
        'runestone': ('Runestone', '📜'),
        'ruins': ('Ruins or tower', '🏰'),
        'village': ('Village', '🛖'),
        'shipwreck': ('Shipwreck', '🚢'),
        'danger': ('Danger', '⚠️'),
        'poi': ('Custom marker', '📍'),
    },
    'Dungeons': {
        'dungeon': ('Dungeon', '💀'),
        'burial_chamber': ('Burial chambers', '🪦'),
        'troll_cave': ('Troll cave', '🕳️'),
        'crypt': ('Sunken crypt', '⚰️'),
        'frost_cave': ('Frost cave', '❄️'),
        'infested_mine': ('Infested mine', '🕸️'),
    },
    'Ores and minerals': {
        'resource': ('Resources', '⛏️'),
        'copper': ('Copper', '🟠'),
        'tin': ('Tin', '⚪'),
        'iron': ('Iron', '🔩'),
        'silver': ('Silver', '🥈'),
        'black_metal': ('Black metal', '⚫'),
        'flametal': ('Flametal', '🌋'),
        'obsidian': ('Obsidian', '🔮'),
        'flint': ('Flint', '🔺'),
        'crystal': ('Crystal', '💎'),
        'tar': ('Tar pit', '🛢️'),
        'surtling_core': ('Surtling cores', '☄️'),
        'chitin': ('Leviathan', '🐚'),
        'dragon_egg': ('Dragon egg', '🥚'),
        'soft_tissue': ('Soft tissue', '🧠'),
        'sap': ('Sap', '💧'),
    },
    'Wood': {
        'fine_wood': ('Fine wood', '🪵'),
        'core_wood': ('Core wood', '🌲'),
        'ancient_bark': ('Ancient bark', '🪓'),
        'yggdrasil_wood': ('Yggdrasil wood', '🌳'),
    },
    'Plants and food': {
        'raspberries': ('Raspberries', '🍓'),
        'blueberries': ('Blueberries', '🫐'),
        'cloudberries': ('Cloudberries', '🍊'),
        'mushrooms': ('Mushrooms', '🍄'),
        'thistle': ('Thistle', '🌸'),
        'dandelion': ('Dandelion', '🌼'),
        'carrot': ('Carrot seeds', '🥕'),
        'turnip': ('Turnip seeds', '🌱'),
        'onion': ('Onion seeds', '🧅'),
        'barley': ('Barley', '🌾'),
        'flax': ('Flax', '🧵'),
        'magecap': ('Magecap', '🧙'),
        'jotun_puffs': ('Jotun puffs', '🍡'),
        'beehive': ('Beehive', '🐝'),
        'fishing': ('Fishing spot', '🐟'),
    },
    'Creatures': {
        'boar': ('Boars', '🐗'),
        'deer': ('Deer', '🦌'),
        'wolf': ('Wolves', '🐺'),
        'lox': ('Lox', '🐂'),
        'hen': ('Hens', '🐔'),
        'serpent': ('Serpent', '🐍'),
    },
}
KINDS = {kind: value for group in KIND_GROUPS.values() for kind, value in group.items()}
