/**
 * A turn cut off by the response cap (stopReason "length") with no tool call ends the run, and nothing
 * wakes the lead again until some event does (session 25: lead-b's turns were cut six times, it slept
 * 20:34-20:43 and 20:53-20:57 until a human pinged it). After such a turn settles, the lead is told to
 * act now. At most MAX_NUDGES in a row: a model that keeps running to the cap isn't helped by more.
 */

export const MAX_NUDGES = 2;

export const NUDGE_TEXT =
  "[factorio] Your last turn was cut off at the response limit before it called a tool, so nothing was done. " +
  "Act now: decide from what you know, keep the reasoning short, and call the tools (start jobs on your bodies). " +
  "Work a layout out with fac_entities / fac_trace_belt results rather than in your head.";

type Msg = { role?: string; stopReason?: string; content?: { type?: string }[] };

/** True when an assistant message was stopped by the token cap without calling any tool. */
export function cutOffWithoutTools(m: Msg | undefined): boolean {
  if (!m || m.role !== "assistant" || m.stopReason !== "length") return false;
  return !(m.content ?? []).some((c) => c?.type === "toolCall");
}

/** Tracks cut-off turns; `settle()` says whether to nudge now. */
export class CutoffWatch {
  private pending = false;
  private streak = 0;

  turn(m: Msg | undefined): void {
    if (cutOffWithoutTools(m)) {
      this.pending = true;
    } else if (m?.role === "assistant" && (m.content ?? []).some((c) => c?.type === "toolCall")) {
      this.pending = false;
      this.streak = 0;
    }
  }

  settle(): boolean {
    if (!this.pending) return false;
    this.pending = false;
    if (this.streak >= MAX_NUDGES) return false;
    this.streak += 1;
    return true;
  }
}
