# Lessons

Shared by every lead, true in any world. Proposed by the leads (`fac_note` kind=lesson) and
curated by the reviewer. Trust these over your own guesses; if one turns out wrong, say so
in a note and the reviewer will retire it.

- **L7** Every belt line needs a terminus that removes items (an inserter into a machine or chest). A line with no terminus backs up, and a line fed from both ends with none recirculates and jams every machine feeding it.
- **L15** A belt ending into the SIDE of another belt puts its items onto the near lane only. It stops only when that lane is full and not moving, which looks like 'the merge doesn't work': check the target lane's contents. A template input that wants one lane (its port note says so) is fed by side-loading onto that lane.
- **L21** Pass a check by building, never by removing working machines. To rebuild something, fac_rebuild_start first and put the replacement up.
- **L30** Labs consume a pack only while every pack the research needs is present: a large red buffer with 0/min consumption means another pack ran out. Check which pack the research needs before touching the red feed.
- **L39** Never lift an electric pole to clear a lane: it powers the inserters around it, and they stall silently (waiting for source or space, not no_power). If a pole must move, place the replacement within reach first.
- **L44** A belt that side-loads into a perpendicular line feeds THAT line's direction, not yours. Placement errors name only the first blocking tile: check the whole span before placing again.
- **L50** A jam can show up machines downstream of its cause: an unfiltered taker on a mixed belt passes junk onward. Trace downstream when a belt jams.
