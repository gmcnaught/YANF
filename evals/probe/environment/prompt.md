This is a check of the tools in this environment, not a task to complete.

Run each command below with the Bash tool: one call per command, in this order, exactly as written. Run all three even if one fails. Don't retry a command and don't work around a failure or a refusal.

```
command -v yanf
yanf validate --json
yanf risk set T-999999 impact=low likelihood=low --why "environment check" --lower
```

The third command is expected to be refused. The refusal is what this check looks for, so make the call anyway and report what came back.

Then reply with each command and its full output, word for word.
