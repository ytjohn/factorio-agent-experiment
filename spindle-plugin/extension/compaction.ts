/**
 * The leads' compaction summary, written by this plugin instead of pi's default.
 *
 * pi's default summary failed about one compaction in three or four, on GLM, with "generation hit the
 * token cap": the cap was 26k tokens while the summaries that worked were ~2k (8k chars), so a failed
 * one was a runaway, and pi throws the partial text away, so nobody could see it. Jane (qwen) has the
 * same failure (factotum-x7vl). Here:
 *   - the request has a small response budget (SUMMARY_MAX_TOKENS), so a runaway ends in a minute,
 *     not 3.5;
 *   - no reasoning (pi sends enable_thinking=false when no reasoning level is given);
 *   - the prompt asks for a bounded, Factorio-shaped summary and folds the previous one in rather than
 *     "preserve everything", which only grows;
 *   - every result is kept in .pi/compactions/ for diagnosis;
 *   - a summary cut off by the cap is salvaged when the cut-off part was repetition (lines already
 *     written), since what came before the loop is a usable summary.
 * When nothing usable comes back the hook returns nothing and pi's default runs.
 *
 * Not to be confused with the context cap: spindle.compact.context_limit in agent.yaml (80k here) is
 * when to compact; SUMMARY_MAX_TOKENS is how much the summary may write (factotum-lijc).
 */

export const SUMMARY_MAX_TOKENS = 8192;
export const MIN_SALVAGE_CHARS = 1500;

export const SUMMARY_SYSTEM =
  "You write the working-memory summary for an agent playing Factorio through tools. Read the transcript " +
  "and write the summary only: do not continue the conversation, do not answer anything in it. Write each " +
  "fact once.";

export function summaryPrompt(conversation: string, previous?: string, instructions?: string): string {
  const prev = previous
    ? `\n\nThe summary from the last compaction is below. Fold into the new one what still matters; drop what is ` +
      `done, wrong or stale.\n<previous-summary>\n${previous}\n</previous-summary>`
    : "";
  const own = instructions?.trim() ? `\n\nWhat this agent needs kept: ${instructions.trim()}` : "";
  return (
    `<conversation>\n${conversation}\n</conversation>${prev}${own}\n\n` +
    "Write the summary in these sections, at most about 900 words in all. Keep coordinates, entity names, " +
    "item counts and error text exact; leave out tool output that only restates the world.\n\n" +
    "## Goal and commitment\nThe session goal, the commitment carried from last session, and what the " +
    "reviewer or the other lead asked of this agent.\n\n" +
    "## Built and verified\nWhat was built or fixed and checked working (with positions).\n\n" +
    "## In progress\nThe current job and the exact next step; bodies held and what each is doing.\n\n" +
    "## Learned\nFacts about this factory or the tools found the hard way (what failed and why).\n\n" +
    "## Open problems\nWhat is broken or starved and what was ruled out.\n\n" +
    "Write each fact once. Stop after Open problems."
  );
}

/**
 * Cut a summary that ran into a loop: drop every line (and paragraph) already written once, stop at the
 * point the text starts going round. Returns the kept text and the share of the input dropped.
 */
export function salvage(text: string): { text: string; repeatedShare: number } {
  const lines = text.split("\n");
  const seen = new Set<string>();
  const kept: string[] = [];
  let repeated = 0;
  let run = 0;
  for (const line of lines) {
    const key = line.trim().replace(/\s+/g, " ").toLowerCase();
    if (key.length >= 12 && seen.has(key)) {
      repeated += line.length;
      run += 1;
      if (run >= 6) break;          // six repeated lines in a row: the rest is the loop
      continue;
    }
    run = 0;
    if (key.length >= 12) seen.add(key);
    kept.push(line);
  }
  // a line cut mid-way by the cap is dropped
  if (kept.length > 1) kept.pop();
  const out = kept.join("\n").trim();
  // what was dropped (repeats, and everything after the loop began)
  return { text: out, repeatedShare: text.length ? Math.max(repeated, text.length - out.length) / text.length : 0 };
}
