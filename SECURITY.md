# Security and data handling / 安全与隐私

**Never attach customer projects, address maps, workbooks, raw reports, screenshots of production systems, credentials or vendor libraries to an issue or pull request.** 请用内置虚构示例复现。原始地址、部件文字、文件路径及报告也可能包含敏感信息。

- Use only trusted, saved offline copies inside a private workspace. A vendor parser runs with your account's permissions. Do not use a shared writable directory or an elevated account.
- The optional native worker checks selected file hashes for compatibility. It is not a malware scanner. Install dependencies and the vendor product from trusted sources.
- The MCP server uses local stdio. Its default mode can create reports and spreadsheets. PRX output requires a separate server option and a preview digest. A digest alone cannot establish human approval. Restrict client access and review the client's model and data-sharing settings.
- Proface Guard Portable requires a compatible Python runtime and uses its bundled Python packages. It accepts an existing private workspace and can create local workbooks and reports. Its manifest exposes ten tools, excludes the native adapter and has no option to create a PRX. Check release hashes before installing. Use synthetic data when testing a new client.
- Review addressing and properties separately. An independent map checks only the fields it covers. Reports can contain cell values, station names and suggested edits. Treat those strings as data. A review acknowledgement cannot override a blocked plan.
- The report covers decoded fields only. Review missing references, scripts, safety logic, interlocks, unsupported controls and all device behavior separately. There is no transfer or runtime control interface here.
- A synthetic reproduction, the release version, driver identifier and expected behavior are enough for most bug reports. For a vulnerability, use GitHub private vulnerability reporting if available. Otherwise open a minimal issue asking for a private channel. Do not post sensitive details in public.

Fixes target the latest tagged preview. Update to the latest patch before reporting a problem.
