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
PATH_FIELDS = frozenset({"folder", "project", "workbook", "observed", "blueprint",
                         "mapping", "reference", "report"})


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


def _policy(*, reference=False):
    items = dict(
        allow_d_zr=dict(type="boolean", default=False,
                        description="Opt in to D ↔ ZR only. Same PLC, MIT_SLMP/MIT_QETH, whole 16/32-bit words."),
        resolve_short=dict(type="boolean", default=False,
                           description="Resolve a bare G address against its own explicit F device. Never switch PLCs."))
    if reference:
        items["reference"] = _path("Optional independent map .xlsx. Wrong or omitted changes block the plan. "
                                   "Changes outside the map require review.")
    return items


def _ack():
    return dict(type="boolean", default=False,
                description="Set only after human review of flagged rows. Cannot bypass blocking errors.")


def _edits():
    return dict(type="array", minItems=1, maxItems=500,
                description="Instead of a Parts workbook, provide explicit old/new edits on exact screen/part IDs.",
                items=_schema(
                    parts=dict(type="array", minItems=1, maxItems=5000, uniqueItems=True,
                               items={"type": "string"}, description="Exact IDs such as B1/SL_0001"),
                    field=dict(type="string", enum=["x", "y", "width", "height", "word_action", "word_constant",
                                                   "fill_0", "fill_1", "frame_0", "frame_1"],
                               description="Reviewed property name. Direction is add or subtract."),
                    old=dict(type=["string", "integer"], description="Exact current value for every selected part."),
                    new=dict(type=["string", "integer"], description="New value. Colors use #RRGGBB.")))


def _parts(apply=False):
    args = dict(project=_project(), folder=_folder(), workbook=_path("Filled Parts .xlsx from guard_parts."),
                edits=_edits())
    if apply:
        args.update(approval=_approval("guard_part_edit"), acknowledge_review=_ack())
    schema = _schema(**args, optional=("workbook", "edits", "acknowledge_review"))
    schema["oneOf"] = [{"required": ["workbook"]}, {"required": ["edits"]}]
    return schema


def _rules():
    arrays = {k: dict(type="array", items={"type": "string"}, minItems=1, uniqueItems=True)
              for k in ("screens", "parts", "fields", "keep")}
    return dict(type="object", additionalProperties=False, description=(
        "Use offsets by area, exact replacements or literal substrings. Filter by screens, parts or fields. "
        "keep takes explicit screen/part or screen/part/field IDs. node limits address offsets only."),
        properties=dict(**arrays, node=dict(type="string"),
                        offsets=dict(type="object", additionalProperties={"type": "integer"}),
                        replacements=dict(type="object", additionalProperties={"type": "string"}),
                        substrings=dict(type="object", additionalProperties={"type": "string"})))


def _draft(mapping=False):
    args = dict(workbook=_path("Complete exported Changes .xlsx. Start with G empty for new rules or imports."),
                folder=_folder(), conflict_policy=dict(type="string", enum=["block", "keep"], default="block",
                description="keep clears all sides of overlapping moves and rechecks for cascades."),
                zh=_zh(), **_policy())
    if mapping:
        args["mapping"] = _path("One visible .xlsx sheet. Old/new addresses, axis table or exact slot map.")
    else:
        args["rules"] = _rules()
    return _schema(**args, optional=("conflict_policy", "zh", "rules", "allow_d_zr", "resolve_short"))


def _review_tools(portable):
    tools = [
        Tool(name="guard_bulk_plan", title="Draft batch address and caption changes",
             description="Generate draft.xlsx and review reports. Use area offsets and Chinese text rules, "
                         "or omit rules to resolve conflicts in an existing plan with conflict_policy=keep. "
                         "No project is written. Recheck the draft with guard_preview.",
             inputSchema=_draft(), annotations=_hints()),
        Tool(name="guard_import_map", title="Match Excel point lists to a Guard export",
             description="Import ordinary address pairs, station/axis tables or exact screen/part/field maps. "
                         "Check unmatched entries before using draft.xlsx. Keep originals and interlocks unchanged.",
             inputSchema=_draft(mapping=True), annotations=_hints()),
        Tool(name="guard_consistency_check", title="Check edits against an independent reference",
             description="Read two workbooks. Flag split references, arithmetic bases and possible command/feedback "
                         "reversals. Distinguish wrong, omitted and uncovered changes. No files are created.",
             inputSchema=_schema(workbook=_book(), reference=_path("An independent mapping .xlsx."),
                                 optional=("allow_d_zr", "resolve_short"), **_policy()),
             annotations=_hints(read_only=True)),
        Tool(name="guard_report", title="Read a page of Guard report rows",
             description="Page filtered rows and unfiltered batch errors in parallel. Follow next_offset even when "
                         "results is empty. Check report_status, issue_count, review_count and batch_errors for "
                         "the whole report. Only total and results are filtered. Inspect G cells and reasons. "
                         "Stored reports never authorize changes.",
             inputSchema=_schema(report=_path("Existing report.json."),
                                 view=dict(type="string", enum=["issues", "review", "held", "changes", "all"],
                                           default="issues", description="Select a subset of fields."),
                                 offset=dict(type="integer", minimum=0, maximum=2**31 - 1, default=0,
                                             description="Zero-based offset in both rows and batch errors."),
                                 limit=dict(type="integer", minimum=1, maximum=50, default=20,
                                            description="Maximum entries per list per page, up to 50."),
                                 where=dict(type="object", additionalProperties=False, minProperties=1,
                                            description="Exact screen, part and field. contains finds literal text "
                                                        "inside the key, old/new/actual value or note.",
                                            properties={k: dict(type="string", minLength=1, maxLength=160)
                                                        for k in ("screen", "part", "field", "contains")}),
                                 optional=("offset", "limit", "view", "where")),
             annotations=_hints(read_only=True)),
    ]
    if not portable:
        tools.extend([
            Tool(name="guard_parts", title="Export a component property workbook",
                 description="Export supported Base-screen geometry, stock state colors, and 16-bit switch steps "
                             "to a new Parts .xlsx. Keep separate from the address inventory.",
                 inputSchema=_schema(project=_project(), workbook=_path("New property .xlsx."), zh=_zh(),
                                     optional=("zh",)), annotations=_hints()),
            Tool(name="guard_part_edit", title="Preview component edits in memory",
                 description="Use a Parts workbook OR an explicit edit list. Check old values, bounds, overlaps, "
                             "stock colors and add/subtract actions on a temporary copy. No PRX output.",
                 inputSchema=_parts(), annotations=_hints()),
        ])
    return tools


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
            description="Create an offline Excel tutorial and reports. Open start_here for the D220/D221 "
                        "overlap, invalid FX X8 and a G5 caption checked against two- and five-column maps. "
                        "Distinguish unsupported, wrong, omitted and matching edits. No PRX required.",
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
            description="Check inventory, overlaps, split references and command/feedback anomalies. "
                        "Optional D/ZR and independent reference checks. Save report.html and "
                        "report.json in a new folder. " +
                        ("Spreadsheet checks only." if portable else
                         "Include project for native validation before guard_apply. No PRX output."),
            inputSchema=_schema(workbook=_book(), folder=_folder(), **_policy(reference=True),
                                optional=("project", "reference", "allow_d_zr", "resolve_short"),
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
                                folder=_folder(), **_policy(reference=True),
                                optional=("reference", "allow_d_zr", "resolve_short")),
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
    tools.extend(_review_tools(portable))
    if write:
        tools.extend([
            Tool(name="guard_part_apply", title="Create a verified property-edited copy",
                 description="Repeat an explicitly reviewed guard_part_edit plan, save a new project and reopen "
                             "it to compare every decoded field, artwork, color, position and supported action.",
                 inputSchema=_parts(apply=True), annotations=_hints()),
            Tool(
                name="guard_apply",
                title="Create and verify an edited PRX copy",
                description="After explicit review of guard_preview with project, recheck the native plan, "
                            "create a new copy and reopen it to verify decoded fields. Never transfer to a device.",
                inputSchema=_schema(project=_project(), workbook=_book(), folder=_folder(),
                                    approval=_approval("guard_preview with project"),
                                    acknowledge_review=_ack(), **_policy(reference=True),
                                    optional=("reference", "allow_d_zr", "resolve_short", "acknowledge_review")),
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
