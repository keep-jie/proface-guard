using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Row = System.Collections.Generic.Dictionary<string, object>;

namespace ProfaceGppro.Worker
{
    // One offline job per process. File names are fixed within a private staging directory.
    internal sealed partial class GpProEngine
    {
        public Row Dispatch(string tool, Row args)
        {
            if (tool == "gppro_doctor") return HandleDoctor();
            string folder = JsonUtil.GetString(args, "folder");
            if (String.IsNullOrWhiteSpace(folder) || !Path.IsPathRooted(folder) ||
                !Directory.Exists(folder) || Path.GetFileName(folder).StartsWith("guard-") == false)
                throw new ArgumentException("Expected a local staging directory.");
            string input = Path.Combine(folder, "input.prx");
            string output = Path.Combine(folder, "result.prx");
            try
            {
                if (tool == "compose") return Compose(args, output);
                bool probe = tool == "property_probe";
                if (tool != "snapshot" && tool != "patch" && tool != "validate" && !probe)
                    throw new ArgumentException("Unknown operation.");
                object gu = _session.OpenProject(input);
                if (tool == "validate") return Validate(gu, args);
                var snapshot = new Row { ["hardware"] = _session.GetHmiAndPlcInfo(gu) };
                var pages = new List<Row>();
                var changes = JsonUtil.GetDictList(args, "changes");
                if ((tool == "patch" || probe) != (changes.Count > 0))
                    throw new ArgumentException("Invalid change set.");
                var groups = changes.ToLookup(c => (JsonUtil.GetString(c, "screen_type"),
                                                    JsonUtil.GetInt(c, "screen", 0)));
                int applied = 0;
                foreach (var screen in _session.ListScreensWithNumbers(gu))
                {
                    string kind = screen.Item1;
                    int number = screen.Item2;
                    if (kind == "GlobalFunction") continue;
                    var edits = groups[(kind, number)].ToList();
                    if (tool == "patch" && edits.Count == 0) continue;
                    var page = _session.LoadScreenQr(gu, screen.Item3);
                    var parts = _parts.InspectScreenParts(gu, page);
                    if (edits.Count == 0)
                    {
                        pages.Add(new Row {
                            ["screen_type"] = kind, ["screen"] = number,
                            ["title"] = _ctx.ReadStringProp(page, 2, 23) ?? "", ["parts"] = parts
                        });
                        continue;
                    }
                    var objects = _parts.EnumerateScreenParts(page);
                    var seen = new HashSet<(int, string)>();
                    foreach (Row edit in edits)
                    {
                        int index = JsonUtil.GetInt(edit, "index", -1);
                        string field = JsonUtil.GetString(edit, "field");
                        if (index < 0 || index >= parts.Count || !seen.Add((index, field)) ||
                            JsonUtil.GetString(parts[index], "parts_id") != JsonUtil.GetString(edit, "parts_id"))
                            throw new InvalidDataException("Ambiguous part or stale index.");
                        PatchField(objects[index], parts[index], edit, field);
                        applied++;
                    }
                    if (probe)
                        pages.Add(new Row {
                            ["screen_type"] = kind, ["screen"] = number,
                            ["title"] = _ctx.ReadStringProp(page, 2, 23) ?? "",
                            ["parts"] = _parts.InspectScreenParts(gu, page)
                        });
                }
                if (applied != changes.Count) throw new InvalidDataException("Missing screen.");
                if (tool == "patch")
                {
                    _session.SaveProject(gu, output);
                    return new Row { ["applied"] = applied, ["check"] = _session.RunErrorCheck(gu) };
                }
                snapshot["pages"] = pages;
                snapshot["check"] = _session.RunErrorCheck(gu);
                return snapshot;
            }
            finally { _session.CloseActiveProject(); }
        }

        private Row Compose(Row args, string output)
        {
            string driver = JsonUtil.GetString(args, "driver");
            var config = new List<Row> { new Row { ["driver"] = driver, ["port"] = "TCP" } };
            object gu = _session.CreateProject("GP-4601T", config, "Demo", null);
            int count = 0;
            var pages = new List<(object qr, Row spec)>();
            foreach (var screen in JsonUtil.GetDictList(args, "screens"))
            {
                var page = _session.UpsertScreen(gu, "Base", JsonUtil.GetInt(screen, "screen", 0),
                    JsonUtil.GetString(screen, "title"), null, null, null);
                pages.Add((page, screen));
            }
            foreach (var page in pages)
                count += _parts.AddParts(gu, page.qr, JsonUtil.GetDictList(page.spec, "parts")).Count;
            _session.SaveProject(gu, output);
            return new Row { ["count"] = count, ["check"] = _session.RunErrorCheck(gu) };
        }

        private Row Validate(object gu, Row args)
        {
            var mgr = _session.GetManager(gu, _ctx.A9dType);
            var rows = new List<Row>();
            foreach (Row item in JsonUtil.GetDictList(args, "items"))
            {
                string input = JsonUtil.GetString(item, "address");
                bool bit = JsonUtil.GetBool(item, "bit");
                object parsed = ParseStandaloneAddress(mgr, input, bit);
                rows.Add(new Row { ["input"] = input, ["normalized"] = _ctx.FormatAle(mgr, parsed) });
            }
            // Measure native static text reflow on the in-memory scratch copy only.
            var measured = new List<Row>();
            var texts = JsonUtil.GetDictList(args, "texts");
            if (texts.Count > 0)
            {
                var groups = texts.ToLookup(c => (JsonUtil.GetString(c, "screen_type"),
                                                    JsonUtil.GetInt(c, "screen", 0)));
                foreach (var screen in _session.ListScreensWithNumbers(gu))
                {
                    var edits = groups[(screen.Item1, screen.Item2)].ToList();
                    if (edits.Count == 0) continue;
                    var page = _session.LoadScreenQr(gu, screen.Item3);
                    var info = _parts.InspectScreenParts(gu, page);
                    var objects = _parts.EnumerateScreenParts(page);
                    foreach (var edit in edits)
                    {
                        int idx = JsonUtil.GetInt(edit, "index", -1);
                        if (JsonUtil.GetString(edit,"field") != "text")
                            throw new InvalidDataException("Only direct text can be measured.");
                        PatchField(objects[idx], info[idx], edit, "text");
                        measured.Add(new Row {
                            ["screen_type"] = screen.Item1, ["screen"] = screen.Item2,
                            ["index"] = idx, ["width"] = _ctx.ReadFloatProp(objects[idx], 2, 4),
                            ["height"] = _ctx.ReadFloatProp(objects[idx], 2, 5)
                        });
                    }
                }
            }
            return new Row { ["items"] = rows, ["texts"] = measured };
        }

        private void PatchField(object part, Row info, Row edit, string field)
        {
            if (JsonUtil.GetBool(info, "unreadable") || JsonUtil.GetInt(info, "actions", 0) > 1)
                throw new InvalidDataException("Complex or unreadable part.");
            string from = JsonUtil.GetString(edit, "old");
            string to = JsonUtil.GetString(edit, "new");
            if (String.IsNullOrEmpty(to)) throw new ArgumentException("No replacement.");
            string type = JsonUtil.GetString(info, "type");
            if (PatchProperty(part, info, type, field, from, to)) return;
            if (field == "text" && type == "text" && JsonUtil.GetString(info, "text") == from &&
                info["indexed"] is bool indexed && !indexed && JsonUtil.GetString(info, "text_ref") == "StringTable#-1")
            {
                _ctx.SetProp(part, 2, new[] {32, 1}, to);
                return;
            }
            if (field.StartsWith("label_") && type == "switch_lamp")
            {
                int slot = Int32.Parse(field.Substring(6));
                var refs = (List<string>)info["label_refs"];
                var labels = (List<string>)info["labels"];
                var paths = (List<int>)info["label_paths"];
                if (refs[slot] != "StringTable#-1" || labels[slot] != from)
                    throw new InvalidDataException("Label is shared or stale.");
                _ctx.SetProp(part, 2, new[] {paths[slot], 0, 1}, to);
                return;
            }
            if (!info.ContainsKey("addresses") ||
                !((Dictionary<string,string>)info["addresses"]).TryGetValue(field, out string old) ||
                old != from)
                throw new InvalidDataException("Old address differs from inspection.");
            int slotId = 0;
            if (type == "data_display" && field == "word_address" &&
                JsonUtil.GetInt(info,"address_type",-1) == 0) slotId = 25;
            if (type == "switch_lamp")
            {
                int key = JsonUtil.GetInt(info, "action_path", 0);
                switch (field)
                {
                    case "bit_address":
                    case "word_address":
                        if (key > 0) slotId = key + 2;
                        break;
                    case "base_address":
                        int action = JsonUtil.GetInt(info, "word_action_code", -1);
                        if (key > 0 && (action == 1 || action == 2))
                            slotId = key + (action == 1 ? 7 : 9);
                        break;
                    case "lamp_bit_address": slotId = 314; break;
                    case "lamp_word_address": slotId = 320; break;
                    // Interlocks are inventoried but never changed here.
                }
            }
            if (slotId == 0) throw new InvalidDataException("Unsupported address slot.");
            _ctx.SetAddressProp(part, 2, new[] {slotId}, to);
        }
    }
}
