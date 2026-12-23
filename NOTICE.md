# Attribution

Proface Guard is an independent, unofficial offline tool. It is not endorsed by Pro-face, Schneider Electric or Mitsubishi Electric.

The C# worker in [native/engine](native/engine) is adapted from [Pro-face GP-Pro EX MCP](https://github.com/jkdodin2003/proface-gpproex-mcp/tree/e6c904966286cda1d37a33863ba53b536d0ec8e2) by its contributors. The original MIT copyright notice and terms are in [native/engine/LICENSE](native/engine/LICENSE) and remain applicable. The adapter narrows the worker interface, adds channel identification, staged field edits and text measurement, and changes switch, lamp, frame and display handling. The Python planner, review workflow, stdio server, Skill and tests are maintained in this repository.

No vendor executable, parts library, DLL, license key or machine project is distributed. The optional native worker loads components from a separate, authorized local installation. Keep the software and sample output on systems where you have the required rights.

The full installer uses separate Python distributions. The portable MCPB includes the original files from three hash-pinned pure Python wheels under `lib/`, including their `.dist-info` license texts. It omits the C# adapter and all vendor software. See [openpyxl](https://pypi.org/project/openpyxl/), [et-xmlfile](https://pypi.org/project/et-xmlfile/) and [defusedxml](https://pypi.org/project/defusedxml/) for their own licenses.
