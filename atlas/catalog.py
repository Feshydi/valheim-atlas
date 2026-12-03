"""Catalogs: biomes and marker kinds. The only place where they are listed.

Their names are in the dictionaries (atlas/locales), under biome.<id>, group.<id> and kind.<id>.
"""
from typing import NamedTuple


class Biome(NamedTuple):
    fill: str
    ink: str


OCEAN = 'ocean'

# Dict order is the legend row order.
BIOMES = {
    'meadows': Biome('#b5c78b', '#74894f'),
    'black_forest': Biome('#50764b', '#345638'),
    'mountains': Biome('#dbe3e4', '#899ba4'),
    'swamp': Biome('#858b5d', '#50583d'),
    'plains': Biome('#d9c483', '#a28c47'),
    'mistlands': Biome('#a7a5b8', '#777589'),
    'ashlands': Biome('#b17b68', '#743f38'),
    'deep_north': Biome('#e4ebed', '#9baeb9'),
    'unknown': Biome('#b5b8ac', '#838c80'),
    OCEAN: Biome('#b0cbd2', '#698f9e'),
}
LAND_BIOMES = BIOMES.keys() - {OCEAN}

# Marker kinds by group: kind -> icon. The groups and their order are those of the kind list.
KIND_GROUPS = {
    'places': {
        'home': '🏠',
        'portal': '🌀',
        'boss': '👑',
        'spawn': '🪨',
        'trader': '💰',
        'dock': '⚓',
        'outpost': '🔥',
        'vegvisir': '🧭',
        'runestone': '📜',
        'ruins': '🏰',
        'village': '🛖',
        'shipwreck': '🚢',
        'danger': '⚠️',
        'poi': '📍',
    },
    'dungeons': {
        'dungeon': '💀',
        'burial_chamber': '🪦',
        'troll_cave': '🕳️',
        'crypt': '⚰️',
        'frost_cave': '❄️',
        'infested_mine': '🕸️',
    },
    'ores': {
        'resource': '⛏️',
        'copper': '🟠',
        'tin': '⚪',
        'iron': '🔩',
        'silver': '🥈',
        'black_metal': '⚫',
        'flametal': '🌋',
        'obsidian': '🔮',
        'flint': '🔺',
        'crystal': '💎',
        'tar': '🛢️',
        'surtling_core': '☄️',
        'chitin': '🐚',
        'dragon_egg': '🥚',
        'soft_tissue': '🧠',
        'sap': '💧',
    },
    'wood': {
        'fine_wood': '🪵',
        'core_wood': '🌲',
        'ancient_bark': '🪓',
        'yggdrasil_wood': '🌳',
    },
    'plants': {
        'raspberries': '🍓',
        'blueberries': '🫐',
        'cloudberries': '🍊',
        'mushrooms': '🍄',
        'thistle': '🌸',
        'dandelion': '🌼',
        'carrot': '🥕',
        'turnip': '🌱',
        'onion': '🧅',
        'barley': '🌾',
        'flax': '🧵',
        'magecap': '🧙',
        'jotun_puffs': '🍡',
        'beehive': '🐝',
        'fishing': '🐟',
    },
    'creatures': {
        'boar': '🐗',
        'deer': '🦌',
        'wolf': '🐺',
        'lox': '🐂',
        'hen': '🐔',
        'serpent': '🐍',
    },
}
KINDS = {kind: value for group in KIND_GROUPS.values() for kind, value in group.items()}
