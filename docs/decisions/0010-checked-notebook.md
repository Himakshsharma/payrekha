# 0010: The interface is a checked school notebook

**Replaced by [decision 0013](0013-payment-app.md).**

**Decision.** Both interfaces look like an Indian school notebook. The agent writes on the left in blue
pen. PayRekha checks on the right in red pen. The double red margin between them is the line that no
payment crosses without a check. A mandate reads as a letter of permission, and a payment is a slip of
paper that stops at the margin or passes it.

**Why.** The first version was correct but looked like any other dashboard. Everyone who went to school
knows who writes in blue and who marks in red, so the trust boundary needs no explanation.

**How.** `apps/web/src/notebook.css` and `apps/web/src/rules.json` are the only copies of the look and
of the rule wording. The React app imports them and the hosted app reads the same files.

**Limits.** A mark always comes with a word, so colour is never the only signal. The dark theme is a
blackboard. Text that the shop or the agent wrote is still shown as plain, unchecked text.
