"""The public tools/list contract. Importing it needs only the standard library."""
from __future__ import annotations

from typing import TypedDict

from .address import PROFILES, require


class Tool(TypedDict):
    name: str
    title: str
    description: str
    inputSchema: dict
    annotations: dict[str, bool]


def _schema(*, optional=(), **properties):
    return dict(type="object", additionalProperties=False, properties=properties,
                required=[key for key in properties if key not in optional])


def _hints(*, read_only=False):
    # Creating a fresh report is still a file write. Retrying with the same output fails.
    return dict(readOnlyHint=read_only, destructiveHint=False,
                idempotentHint=read_only, openWorldHint=False)


# Path validation uses the argument name, never the identity of a schema dictionary.
PATH_FIELDS = frozenset({"folder", "project", "workbook", "observed", "blueprint"})


def _path(note):
    return dict(type="string", minLength=1, maxLength=512,
                description=note + " Relative to the private workspace. No links or parent paths.")


def _folder():
    return _path("New output folder. Choose a different name for each run.")


def _project():
    return _path("Existing trusted, saved and unencrypted .prx copy for GP-Pro EX 4.09.450.")


def _book():
    return _path("Planned Guard .xlsx. Keep original fields in A-F. Edit only column G.")


def _blueprint():
    return _path("GP-4601T JSON blueprint in the format of examples/starter.json.")


def _zh():
    return dict(type="boolean", default=False, description="Use Chinese Excel column headings.")


def _approval(tool):
    return dict(type="string", pattern="^[0-9a-f]{64}$",
                description=f"Exact digest from {tool} for this plan. Obtain human approval separately.")


def definitions(write=False, *, portable=False) -> list[Tool]:
    """Return fresh objects for each request. Keep full names visible to static readers."""
    require(not (write and portable), "Portable mode cannot create PRX files")
    tools = [
        Tool(
            name="guard_doctor",
            title="Check Proface Guard installation",
            description=("Show local Python and Excel support. Portable mode never opens PRX files."
                         if portable else
                         "Check Python, Excel and the optional GP-Pro EX 4.09.450 adapter. "
                         "Check native_ready before any PRX operation. No project input."),
            inputSchema=_schema(),
            annotations=_hints(read_only=True),
        ),
        Tool(
            name="guard_address",
            title="Decode a PLC address offline",
            description="Check one Mitsubishi or Modbus address against its driver and width. "
                        "Return radix, decimal value and normalized address without PLC access.",
            inputSchema=_schema(
                driver=dict(type="string", enum=list(PROFILES),
                            description="GP-Pro EX driver ID. Mitsubishi X/Y use hex on Q/SLMP and octal on FX."),
                raw=dict(type="string", minLength=1, maxLength=90,
                         description="Include the device name, e.g. [PLC1]X10 or [PLC3]400001."),
                width=dict(type="integer", enum=[1, 16, 32],
                           description="Field width in bits. A 32-bit value occupies two words."),
                offset=dict(type="integer", description="Optional signed displacement in decimal device numbers."),
                optional=("offset",)),
            annotations=_hints(read_only=True),
        ),
        Tool(
            name="guard_demo",
            title="Generate a synthetic Excel tutorial",
            description="Create three sample workbooks and HTML/JSON reports in a new folder. "
                        "Includes a deliberate D220/D221 overlap and an invalid FX X8. No PRX required.",
            inputSchema=_schema(folder=_folder(), zh=_zh(), optional=("zh",)),
            annotations=_hints(),
        ),
    ]
    if not portable:
        tools.append(Tool(
            name="guard_export",
            title="Export a PRX field inventory to Excel",
            description="Read supported addresses and labels from a saved project. Write one new .xlsx "
                        "with source fingerprint and inventory. Requires native support. Inspect exclusions.",
            inputSchema=_schema(project=_project(), workbook=_path("New .xlsx output filename."),
                                zh=_zh(), optional=("zh",)),
            annotations=_hints(),
        ))
    tools.extend([
        Tool(
            name="guard_preview",
            title="Preview Excel edits and address conflicts",
            description="Check inventory integrity, radix, widths and overlaps. Save report.html and "
                        "report.json in a new folder. " +
                        ("Spreadsheet checks only." if portable else
                         "Include project for native validation before guard_apply. No PRX output."),
            inputSchema=_schema(workbook=_book(), folder=_folder(), optional=("project",),
                                **({} if portable else {"project": _project()})),
            annotations=_hints(),
        ),
        Tool(
            name="guard_verify",
            title="Compare planned and observed spreadsheets",
            description="Compare two Guard workbooks and save HTML/JSON reports. Check inventory_integrity "
                        "and mismatches. A spreadsheet match always has native_verified=false.",
            inputSchema=_schema(workbook=_book(),
                                observed=_path("Observed .xlsx with actual values in F and G left blank."),
                                folder=_folder()),
            annotations=_hints(),
        ),
        Tool(
            name="guard_blueprint",
            title="Preview a GP-4601T screen blueprint",
            description="Validate a JSON screen design offline. Save expected controls and geometry in "
                        "composition-preview.json in a new folder. No PRX is created.",
            inputSchema=_schema(blueprint=_blueprint(), folder=_folder()),
            annotations=_hints(),
        ),
    ])
    if write:
        tools.extend([
            Tool(
                name="guard_apply",
                title="Create and verify an edited PRX copy",
                description="After explicit review of guard_preview with project, recheck the native plan, "
                            "create a new copy and reopen it to verify decoded fields. Never transfer to a device.",
                inputSchema=_schema(project=_project(), workbook=_book(), folder=_folder(),
                                    approval=_approval("guard_preview with project")),
                annotations=_hints(),
            ),
            Tool(
                name="guard_compose",
                title="Build and reopen a GP-4601T PRX",
                description="After explicit review of guard_blueprint, create a new offline project from "
                            "the approved design and check it in GP-Pro EX. Requires native support.",
                inputSchema=_schema(blueprint=_blueprint(), folder=_folder(),
                                    approval=_approval("guard_blueprint")),
                annotations=_hints(),
            ),
        ])
    return tools
