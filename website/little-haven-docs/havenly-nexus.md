# Havenly Nexus — Command Reference

Havenly Nexus is the server-side mod that runs on the Little Haven server.
It links Minecraft to Discord, protects areas, locks chests, and gives
staff a small set of built-in edit and flight tools.

**Players install nothing extra for it.** Nexus lives only on the server.
You join with the normal modpack and it just works.

## How it works

- **When you join**, the mod asks the web UI which permission nodes you
  hold. It works that out from your linked Discord account. If it works,
  you see "Connected to the Havenly Home server." in chat. If your
  Discord account is not linked yet, you also see "Link your Discord
  account to unlock permissions."
- **Your permissions are kept for your session** and dropped when you
  leave. A grant made while you are online lands in-game within one
  poll (about 2 seconds) — you do not need to rejoin.
- **If you unlink your Discord account, you lose your permissions.**
  Link it again and they come back. Nothing is deleted.
- **If the web UI goes down**, protection fails closed: joining players
  get no permission nodes, and region and permission changes are
  refused. The only exception is the `bypass-users` list in the server
  config — the people on it can keep building in regions and opening
  locked containers until the web UI is back, and only then.
- Every 2 seconds the mod also checks the web UI for Discord and web
  messages and shows them in-game as `[Discord] <name>: <message>`.

## Permission nodes

There are six permission nodes. They are granted with
`/nexus perms add` (see below) or from the web UI.

| Node | What it lets you do |
|---|---|
| `havenly.mc.region.build` | Build (break and place blocks) inside protected areas. |
| `havenly.mc.region.manage` | Create and delete regions, change region toggles, and grant or remove permission nodes. Held by Purekush and the Little Haven owner. |
| `havenly.mc.lock.bypass` | Staff: open, break, or unlock any locked container. |
| `havenly.mc.edit` | Use `/nexus edit ...` and the edit wand. |
| `havenly.mc.fly` | Turn on moderator flight with `/nexus fly`. |
| `havenly.mc.vanish` | Turn on vanish with `/nexus vanish`. |

## Protecting an area — `/nexus region`

Needs `havenly.mc.region.manage`.

Regions are boxes marked by two corners. Inside a region, breaking and
placing blocks is blocked for everyone who does not hold that region's
build node. Doors, buttons, levers, and containers are also blocked
unless their toggle is turned on. Mobs do not spawn inside a region
unless its mobs toggle is turned on. Explosions, fire spread, lightning
starting fires, and mob griefing (for example creepers and endermen)
are blocked inside regions too. If regions overlap, any region that
says no wins.

When a region is created, a glowing particle border draws around its
edges for about 30 seconds so everyone can see what is protected.
`/nexus region show <name>` draws it again any time.

| Command | What it does | Example |
|---|---|---|
| `/nexus region pos1` | Set corner 1 to the block you are looking at (within 5 blocks), or to your feet if you are looking at air. | `/nexus region pos1` |
| `/nexus region pos2` | Set corner 2 the same way. | `/nexus region pos2` |
| `/nexus region create <name>` | Create a region from pos1 and pos2. | `/nexus region create Main_Spawn` |
| `/nexus region delete <name>` | Delete a region. | `/nexus region delete Main_Spawn` |
| `/nexus region list` | List all regions the mod knows about. | `/nexus region list` |
| `/nexus region info <name>` | Show a region's corners, toggles, build permission, and any regions overlapping it. | `/nexus region info Main_Spawn` |
| `/nexus region show <name>` | Draw the region's outline with particles for about 30 seconds. | `/nexus region show Main_Spawn` |
| `/nexus region toggle <name> <doors\|buttons\|containers\|levers\|mobs> <true\|false>` | Let everyone use one thing inside a region, or let mobs spawn there. Everything else stays blocked. | `/nexus region toggle Main_Spawn containers true` |

Worked example — protect spawn, then let players open chests there:

```
/nexus region pos1
/nexus region pos2
/nexus region create Main_Spawn
/nexus region toggle Main_Spawn containers true
```

Now nobody can break or place blocks in Main_Spawn unless they hold
`havenly.mc.region.build`, but anyone can open containers there. If
someone tries to break a block inside the region without the build
permission, they see "You can't break or place blocks here. Blocked by:
Main_Spawn (needs havenly.mc.region.build)." in chat and the block stays
put. The message names the region that blocked them, so if a spot is
inside an overlapping region with a different build permission, the
message says which one.

Region changes are refused while the web UI is down.

## Locking a container — `/lock`

Everyone can lock their own containers. Locking is free. It works on
chests, trapped chests, barrels, furnaces, shulker boxes, hoppers, and
other containers.

Each `/lock` command arms a mode. Then you click the container to
finish it.

| Command | What it does | Example |
|---|---|---|
| `/lock` | Arm lock mode. Click a container to lock it to you. | `/lock` then click your chest |
| `/lock share <player>` | Arm share-add. Click a locked container to let that player open it. | `/lock share moonworlf` then click the chest |
| `/lock remove <player>` | Arm share-remove. Click a locked container to take a player off it. | `/lock remove moonworlf` then click the chest |
| `/lock unlock` | Arm unlock mode. Click a locked container to unlock it. | `/lock unlock` then click the chest |
| `/lock hopper` | Arm hopper-link mode. Click the hopper first, then the container it may pull from. | `/lock hopper`, click the hopper, then click the chest |

Only the owner — or staff with `havenly.mc.lock.bypass` — can break or
unlock a locked container. A locked container opens only for its owner,
its listed members, or staff with the bypass node.

Hoppers cannot pull from or push into a locked container unless that
exact hopper is linked to that exact container with `/lock hopper`.
Hopper minecarts are not covered — they are not block hoppers.

## Permissions — `/nexus perms`

Needs `havenly.mc.region.manage`.

| Command | What it does | Example |
|---|---|---|
| `/nexus perms add <player> <node>` | Grant a permission node to a Minecraft player. | `/nexus perms add moonworlf havenly.mc.region.build` |
| `/nexus perms remove <player> <node>` | Take a permission node away. | `/nexus perms remove moonworlf havenly.mc.region.build` |
| `/nexus perms check <player>` | Show whether that player is linked and which nodes they hold. | `/nexus perms check moonworlf` |

If the player is online, a grant or removal lands within about 2
seconds — they do not need to rejoin.

## Editing blocks — `/nexus edit`

Needs `havenly.mc.edit`. This is a small, built-in set of editing
tools — not full WorldEdit. It works on the server only, so players
never have to install anything for it.

**Two different corner systems.** `/nexus region pos1/pos2` marks
corners for a protected region. `/nexus edit pos1/pos2` marks corners
for an edit. They are separate — setting edit corners does not touch
your region corners, and the other way round.

### Picking a selection

| Command | What it does | Example |
|---|---|---|
| `/nexus edit pos1` | Set edit corner 1 to the block you are looking at (within 5 blocks), or to your feet. | `/nexus edit pos1` |
| `/nexus edit pos2` | Set edit corner 2 the same way. | `/nexus edit pos2` |
| `/nexus edit wand` | Arm or disarm the edit wand. See below. | `/nexus edit wand` |
| `/nexus edit info` | Show your corners, whether the wand is armed, and the block limit. | `/nexus edit info` |
| `/nexus edit show` | Draw the selection edges with particles for a few seconds, so you can see what you picked. | `/nexus edit show` |
| `/nexus edit clear` | Clear your selection, clipboard, and undo history. | `/nexus edit clear` |

**The wand.** Run `/nexus edit wand` to arm it. Arming **gives you a
wooden axe** called "Nexus Edit Wand" (enchanted) if you do not already
carry one — if your inventory is full, it tells you and does not arm.
While the wand is armed **and** you are holding the wand item (the
server can change it in the config), left-click a block to set pos1 and
right-click a block to set pos2. The wand **stays armed** until you run
`/nexus edit wand` again to turn it off, so one arming covers as many
selections as you need, and it **stays armed if you log out and back
in**. Disarming keeps the axe — you just cannot set corners with it
until you arm the wand again. Holding the axe without arming the wand
does nothing, and arming the wand while holding something else does
nothing — both have to be true, so you do not set corners by accident
while chopping wood.

### Changing blocks

| Command | What it does | Example |
|---|---|---|
| `/nexus edit set <block>` | Fill the whole selection with that block. | `/nexus edit set stone` |
| `/nexus edit replace <from> <to>` | Replace only `<from>` blocks inside the selection. | `/nexus edit replace dirt grass_block` |
| `/nexus edit walls <block>` | Fill only the four side walls of the selection. No floor, no ceiling. | `/nexus edit walls oak_planks` |
| `/nexus edit hollow <block>` | Fill the walls, floor, and ceiling; clear the inside to air. | `/nexus edit hollow stone_bricks` |
| `/nexus edit copy` | Copy the selection into your clipboard. | `/nexus edit copy` |
| `/nexus edit paste` | Paste the clipboard with pos1 as the origin. Set pos1 where you want the copy to land first. | `/nexus edit paste` |
| `/nexus edit undo` | Undo your last edit. | `/nexus edit undo` |
| `/nexus edit redo` | Redo an edit you undid. | `/nexus edit redo` |

Block names are plain block IDs, for example `stone`,
`minecraft:stone`, or `oak_planks`. You cannot use block states such
as `stone[axis=y]`.

**Clearing an area to air.** `/nexus edit set` accepts `air`, and also
`nothing`, `empty`, `clear`, and `remove` — they all mean air:

```
/nexus edit pos1
/nexus edit pos2
/nexus edit set air
```

### Limits and safety

- **At most 32,768 blocks per edit** by default (the server config can
  change it, up to a hard cap of 100,000). A bigger selection is
  refused whole — nothing changes.
- **At most 3 undo steps** are kept per player by default.
- **Both corners must be in the same dimension**, inside the world
  height, and every chunk in the selection must already be loaded.
  If anything is wrong, the error message says what is actually
  wrong — which corner is missing, whether the corners are in
  different dimensions, or how big the selection is compared with
  the limit.
- **Every block is checked before anything changes.** If any block is
  inside a protected region you cannot build in, or is a locked
  container you do not own, the whole edit is refused and nothing
  changes.
- **Chests, furnaces, signs, and other block-entity blocks are
  skipped, not deleted.** The rest of the edit still runs, and the
  message tells you how many were skipped. You also cannot create a
  block-entity block with an edit (for example you cannot
  `/nexus edit set chest`).
- **Undo and redo store block types only, not chest contents.**
  Copy and paste are the same — they copy block types, not what is
  inside a container.
- Your selection, clipboard, and undo history are kept only for your
  session. They are gone when you log out.

## Flying — `/nexus fly`

Needs `havenly.mc.fly`. This is moderator flight in Survival or
Adventure mode, without changing your game mode.

| Command | What it does | Example |
|---|---|---|
| `/nexus fly` | Turn flight on if it is off, off if it is on. | `/nexus fly` |
| `/nexus fly on` | Turn flight on. | `/nexus fly on` |
| `/nexus fly off` | Turn flight off. | `/nexus fly off` |
| `/nexus fly info` | Show whether you can fly right now and whether you are flying. | `/nexus fly info` |

Flight is remembered. It stays on when you log out and back in, when
you die and respawn, and when you switch to Creative and back to
Survival. It is taken away at once if the fly node is removed from
you — even while you are in the air. `/nexus fly info` also reports
whether flight is saved as on.

## Vanish — `/nexus vanish`

Needs `havenly.mc.vanish`. This is the standalone Nexus vanish — not
the admin stick's vanish, which is separate and unchanged.

| Command | What it does | Example |
|---|---|---|
| `/nexus vanish` | Turn vanish on if it is off, off if it is on. | `/nexus vanish` |
| `/nexus vanish on` | Turn vanish on. | `/nexus vanish on` |
| `/nexus vanish off` | Turn vanish off. | `/nexus vanish off` |
| `/nexus vanish info` | Show whether vanish is on. | `/nexus vanish info` |

Vanish makes you invisible **and** hides the items you are holding and
wearing from everyone else — armour and held items do not show up. It
is remembered the same way flight is: it stays on when you log out and
back in, when you die and respawn, and when you change game mode. It
is taken away if the vanish node is removed from you.

## Relay — `/mcrelay`

Op-only (permission level 3).

| Command | What it does | Example |
|---|---|---|
| `/mcrelay status` | Show whether the web UI is reachable, when it last polled, how many unsent messages are queued, and the last error. | `/mcrelay status` |
| `/mcrelay test` | Send one test message to the web UI. | `/mcrelay test` |

## Common jobs

### Protect spawn and let players use containers there

```
/nexus region pos1
/nexus region pos2
/nexus region create Main_Spawn
/nexus region toggle Main_Spawn containers true
```

### Let someone build inside protected areas

```
/nexus perms add moonworlf havenly.mc.region.build
```

### Lock a chest and share it with a friend

```
/lock
```
Click the chest. Then:

```
/lock share moonworlf
```
Click the same chest.

### Clear an area to air

```
/nexus edit wand
```
The wand hands you the Nexus Edit Wand axe. Left-click one corner,
right-click the opposite corner. Then:

```
/nexus edit set air
```

### Give someone the edit tools

```
/nexus perms add moonworlf havenly.mc.edit
```

They can then use `/nexus edit ...` and the wand. Take it away with
`/nexus perms remove moonworlf havenly.mc.edit`.

### Give someone flight

```
/nexus perms add moonworlf havenly.mc.fly
```

They can then use `/nexus fly`. Removing the node turns their flight
off at once.

### Give someone vanish

```
/nexus perms add moonworlf havenly.mc.vanish
```

They can then use `/nexus vanish`. Removing the node turns their
vanish off.
