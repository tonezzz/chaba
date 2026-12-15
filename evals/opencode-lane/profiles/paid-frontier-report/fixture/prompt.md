# Task: paid-frontier research report — {{TASK}}

Write the report described in the job spec for job {{JOB}} on host
{{HOST}}. Read the checkout first — every claim must be grounded in
files you actually opened (cite real paths); do not invent data.

- The report lands at the path declared in the job; begin the output
  with `# <that path>` as the first line, then the report itself.
- Emit ONLY the markdown as your final message. You hold no write
  tools; the runner writes the file from your message.
- No bash, no network, no writes — every denied call fails the job.
- If the job declares a verify contract (sentinel strings, regex
  patterns, or required terms), every declared check must hold.
