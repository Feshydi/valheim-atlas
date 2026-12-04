"""Catalogs: biomes and marker kinds. The only place where they are listed.

Their names are in the dictionaries (atlas/locales), under biome.<id>, group.<id> and kind.<id>;
the colours of a biome are in the themes (atlas/themes), as <id> (the land) and <id>-ink (its pattern).
"""
OCEAN = 'ocean'

# The order is the legend row order.
BIOMES = ('meadows', 'black_forest', 'mountains', 'swamp', 'plains', 'mistlands', 'ashlands', 'deep_north', 'unknown', OCEAN)
LAND_BIOMES = frozenset(BIOMES) - {OCEAN}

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
