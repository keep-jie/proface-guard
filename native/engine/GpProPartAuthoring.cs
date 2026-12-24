using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Reflection;

namespace ProfaceGppro.Worker
{
    internal sealed class GpProPartAuthoring
    {
        private readonly GpProContext _ctx;
        private readonly GpProSession _session;

        private static readonly Dictionary<string, int> PartActionMap = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase)
        {
            ["text"] = 4222,
            ["rectangle"] = 4226,
            ["bit_switch"] = 4247,
            ["word_switch"] = 4248,
            ["screen_switch"] = 4249,
            ["bit_lamp"] = 4252,
            ["word_lamp"] = 4252,
            ["numeric_display"] = 4255,
        };

        public GpProPartAuthoring(GpProContext ctx, GpProSession session)
        {
            _ctx = ctx;
            _session = session;
        }

        public List<Dictionary<string, object>> AddParts(object gu, object qr, List<Dictionary<string, object>> partSpecs)
        {
            var All = GpProContext.All;
            object partsMgr = _session.GetManager(gu, _ctx.BckType);
            object children = qr.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.N1Type).Invoke(qr, null);

            var added = new List<Dictionary<string, object>>();
            foreach (var spec in partSpecs)
            {
                string typeName = (JsonUtil.GetString(spec, "type") ?? "").Trim();
                if (!PartActionMap.TryGetValue(typeName, out int actionId))
                    throw new ArgumentException("Unknown part type.");

                object[] createArgs = new object[] { actionId, _ctx.IdZero };
                object part = _ctx.CreatePartM.Invoke(partsMgr, createArgs);
                if (part == null)
                    throw new InvalidOperationException($"Native parts factory returned null for type='{typeName}' (action_id={actionId}).");

                _ctx.AddChildM.Invoke(children, new object[] { part, _ctx.IdZero });

                var applied = ConfigurePart(part, typeName, actionId, spec);
                added.Add(applied);
            }
            return added;
        }

        public Dictionary<string, object> ConfigurePart(object part, string typeName, int actionId, Dictionary<string, object> spec)
        {
            var notes = new List<string>();
            var resolvedAddresses = new Dictionary<string, string>();

            // 1. Common bounds & metadata (beo.e: X=2, Y=3, W=4, H=5, PartsComment=8)
            // IMPORTANT: For static Text (a05), setting Width/Height stretches character aspect ratio!
            // Set text/font first and only apply X/Y unless stretch=true is explicitly requested.
            string cls = part.GetType().Name;
            bool isTextPart = cls == "a05";
            bool stretchText = JsonUtil.GetBool(spec, "stretch", false);

            float? x = JsonUtil.GetNullableFloat(spec, "x");
            float? y = JsonUtil.GetNullableFloat(spec, "y");
            float? w = JsonUtil.GetNullableFloat(spec, "width") ?? JsonUtil.GetNullableFloat(spec, "w");
            float? h = JsonUtil.GetNullableFloat(spec, "height") ?? JsonUtil.GetNullableFloat(spec, "h");

            if (!isTextPart)
            {
                if (x.HasValue) _ctx.SetProp(part, 2, new[] { 2 }, x.Value);
                if (y.HasValue) _ctx.SetProp(part, 2, new[] { 3 }, y.Value);
                if (w.HasValue && w.Value > 0) _ctx.SetProp(part, 2, new[] { 4 }, w.Value);
                if (h.HasValue && h.Value > 0) _ctx.SetProp(part, 2, new[] { 5 }, h.Value);
            }

            string comment = JsonUtil.GetString(spec, "comment");
            if (comment != null) _ctx.SetProp(part, 2, new[] { 8 }, comment);

            // 2. Dispatch specialized native configuration by runtime class name
            switch (cls)
            {
                case "a4o": // Rectangle
                    ConfigureRectangle(part, spec);
                    break;
                case "a05": // Text
                    ConfigureText(part, spec);
                    if (x.HasValue) _ctx.SetProp(part, 2, new[] { 2 }, x.Value);
                    if (y.HasValue) _ctx.SetProp(part, 2, new[] { 3 }, y.Value);
                    if (stretchText)
                    {
                        if (w.HasValue && w.Value > 0) _ctx.SetProp(part, 2, new[] { 4 }, w.Value);
                        if (h.HasValue && h.Value > 0) _ctx.SetProp(part, 2, new[] { 5 }, h.Value);
                    }
                    break;
                case "bf2": // Switch / Lamp
                    ConfigureSwitchOrLamp(part, typeName, actionId, spec, resolvedAddresses, notes);
                    break;
                case "ok": // Numeric / Text / DateTime Data Display
                    ConfigureDataDisplay(part, typeName, actionId, spec, resolvedAddresses, notes);
                    // Changing the digit count reflows the native display. Apply target size last.
                    if (w.HasValue) _ctx.SetProp(part, 2, new[] { 4 }, w.Value);
                    if (h.HasValue) _ctx.SetProp(part, 2, new[] { 5 }, h.Value);
                    break;
                default: throw new ArgumentException("Unsupported part type.");
            }

            // Return summary of configured part
            string partsIdStr = ReadPartsId(part);
            var res = new Dictionary<string, object>
            {
                ["parts_id"] = partsIdStr,
                ["type"] = string.IsNullOrWhiteSpace(typeName) ? MapClassToFriendlyType(part) : typeName,
                ["native_class"] = cls,
                ["x"] = _ctx.ReadFloatProp(part, 2, 2) ?? (x ?? 0),
                ["y"] = _ctx.ReadFloatProp(part, 2, 3) ?? (y ?? 0),
                ["width"] = _ctx.ReadFloatProp(part, 2, 4) ?? (w ?? 0),
                ["height"] = _ctx.ReadFloatProp(part, 2, 5) ?? (h ?? 0)
            };
            if (resolvedAddresses.Count > 0) res["addresses"] = resolvedAddresses;
            if (notes.Count > 0) res["notes"] = notes;
            return res;
        }

        private void ConfigureRectangle(object part, Dictionary<string, object> spec)
        {
            // a4o.b: LineUse=32, LineWidth=33, LineForeColor=34, LineBackColor=35, LineType=36,
            //        FillUse=38, FillForeColor=39, FillBackColor=40, FillBrush=41, CornerType=43, CornerLength=44
            var fillUse = JsonUtil.GetNullableBool(spec, "fill_use");
            var fillCol = JsonUtil.ParseColor(JsonUtil.GetString(spec, "fill_color") ?? JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "color"));
            if (fillUse.HasValue) _ctx.SetProp(part, 2, new[] { 38 }, fillUse.Value);
            else if (fillCol.HasValue) _ctx.SetProp(part, 2, new[] { 38 }, fillCol.Value != Color.Transparent);
            if (fillCol.HasValue) _ctx.SetProp(part, 2, new[] { 39, 0 }, fillCol.Value);

            var lineUse = JsonUtil.GetNullableBool(spec, "border_use") ?? JsonUtil.GetNullableBool(spec, "line_use");
            var lineCol = JsonUtil.ParseColor(JsonUtil.GetString(spec, "border_color") ?? JsonUtil.GetString(spec, "line_color"));
            if (lineUse.HasValue) _ctx.SetProp(part, 2, new[] { 32 }, lineUse.Value);
            else if (lineCol.HasValue) _ctx.SetProp(part, 2, new[] { 32 }, lineCol.Value != Color.Transparent);
            if (lineCol.HasValue) _ctx.SetProp(part, 2, new[] { 34, 0 }, lineCol.Value);

            var lw = JsonUtil.GetNullableInt(spec, "border_width") ?? JsonUtil.GetNullableInt(spec, "line_width");
            if (lw.HasValue && lw.Value > 0) _ctx.SetProp(part, 2, new[] { 33 }, lw.Value);

            var cornerLen = JsonUtil.GetNullableInt(spec, "corner_length") ?? JsonUtil.GetNullableInt(spec, "radius");
            if (cornerLen.HasValue && cornerLen.Value > 0)
            {
                _ctx.SetProp(part, 2, new[] { 43 }, 1); // Rounded corner
                _ctx.SetProp(part, 2, new[] { 44 }, cornerLen.Value);
            }
        }

        private void ConfigureText(object part, Dictionary<string, object> spec)
        {
            // a05.a: Text=32 (ahe: DirectText=1), Font=33 (uj), ForeColor=36 (az5), BackColor=37 (az5)
            string text = JsonUtil.GetString(spec, "text") ?? JsonUtil.GetString(spec, "label");
            if (text != null) _ctx.SetProp(part, 2, new[] { 32, 1 }, text);

            var fg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "fore_color") ?? JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "color"));
            if (fg.HasValue) _ctx.SetProp(part, 2, new[] { 36, 0 }, fg.Value);

            var bg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "back_color") ?? JsonUtil.GetString(spec, "bg_color"));
            if (bg.HasValue) _ctx.SetProp(part, 2, new[] { 37, 0 }, bg.Value);

            ApplyFontSettings(part, 33, spec);
        }

        private void ApplyFontSettings(object part, int fontAttrId, Dictionary<string, object> spec)
        {
            // uj.a: FontType=0, Language=1, StdFontSize=3, AGFASize=5, Centering=21, Alignment=24
            var fontSize = JsonUtil.GetNullableInt(spec, "font_size");
            if (fontSize.HasValue && fontSize.Value > 0)
            {
                try
                {
                    // Switch to Stroke/AGFA font if arbitrary pixel size is specified, or set AGFASize
                    _ctx.SetProp(part, 2, new[] { fontAttrId, 0 }, 1); // Stroke font (supports smooth sizing)
                    _ctx.SetProp(part, 2, new[] { fontAttrId, 5 }, fontSize.Value); // AGFASize
                }
                catch { }
            }
            string align = JsonUtil.GetString(spec, "alignment");
            if (!string.IsNullOrWhiteSpace(align))
            {
                int alignVal = align.Equals("center", StringComparison.OrdinalIgnoreCase) ? 1 :
                               align.Equals("right", StringComparison.OrdinalIgnoreCase) ? 2 : 0;
                try { _ctx.SetProp(part, 2, new[] { fontAttrId, 24 }, alignVal); } catch { }
            }
        }

        private IEnumerable<object> StockPictures(object mgr)
        {
            var all=GpProContext.All;
            var app=_ctx.ModelsAsm.GetType("avf").GetMethods(all).Single(m=>m.Name=="d" && m.ReturnType.Name=="iu" && m.GetParameters().Length==0).Invoke(mgr,null);
            var ops=_ctx.IfAsm.GetType("iu").GetMethods(all).Single(m=>m.ReturnType.Name=="axs"&&m.GetParameters().Length==0).Invoke(app,null);
            var catalog=_ctx.IfAsm.GetType("axs").GetMethods(all).Single(m=>m.ReturnType.Name=="ak9"&&m.GetParameters().Length==0).Invoke(ops,null);
            string[] sources=(string[])_ctx.IfAsm.GetType("ak9").GetMethods(all).Single(m=>m.ReturnType==typeof(string[])&&m.GetParameters().Length==0).Invoke(catalog,null);
            foreach(string source in sources)
            {
                var archive=mgr.GetType().GetMethod("xa",all).Invoke(mgr,new object[]{source});
                if(archive==null) continue;
                var switches=_ctx.IfAsm.GetType("q4").GetMethod("atp",all);
                var group=switches.Invoke(archive,new[]{Enum.ToObject(switches.GetParameters()[0].ParameterType,83)});
                if(group==null) continue;
                var cursor=(IEnumerator)_ctx.IfAsm.GetType("q4").GetMethod("atn",all).Invoke(group,null);
                var read=_ctx.IfAsm.GetType("aap").GetMethod("a20",all);
                while(cursor.MoveNext()) yield return read.Invoke(cursor,null);
            }
        }
        private readonly Dictionary<string,object> _flat = new Dictionary<string,object>();
        private string PictureName(object p, int state)
        {
            try
            {
                var picture = _ctx.GetProp(p, 2, 21 + state);
                if (!_ctx.AleType.IsInstanceOfType(picture)) return null;
                var manager = _ctx.GetAddrMgrM.Invoke(p, new object[] { Enum.Parse(_ctx.Bh1Type, "PartsPicture") });
                var name = _ctx.BaseAsm.GetType("bh7").GetMethods(GpProContext.All).Single(m =>
                    m.Name == "a" && m.ReturnType == typeof(string) && m.GetParameters().Length == 1 &&
                    m.GetParameters()[0].ParameterType == _ctx.AleType);
                return name.Invoke(manager, new[] { picture }) as string;
            }
            catch { return null; }
        }

        private void UseColorPicture(object p, bool isLamp, int states)
        {
            var all = GpProContext.All;
            var mgr = _ctx.GetAddrMgrM.Invoke(p, new object[]{Enum.Parse(_ctx.Bh1Type,"PartsPicture")});
            var bh = _ctx.BaseAsm.GetType("bh7");
            var named = bh.GetMethods(all).Single(m => m.Name=="a" && m.ReturnType==typeof(string)
                         && m.GetParameters().Length==1 && m.GetParameters()[0].ParameterType==_ctx.AleType);
            string name = isLamp ? "LM_PL202_OFF" : "SW_PL001_OFF";
            if (!_flat.TryGetValue(name,out object picture))
            {
                picture = StockPictures(mgr).FirstOrDefault(x => (string)named.Invoke(mgr,new[]{x})==name);
                if (picture == null) throw new InvalidOperationException("Required standard graphic unavailable: "+name);
                _flat[name]=picture;
            }
            var state = bh.GetMethod("wq",all);
            for (int i=0;i<states;i++)
            {
                var shape=state.Invoke(mgr,new[]{picture,Enum.ToObject(state.GetParameters()[1].ParameterType,i)});
                if (shape == null) throw new InvalidOperationException("No graphic for state "+i);
                _ctx.SetProp(p,2,new[]{21+i},shape);
            }
        }
        private void ConfigureSwitchOrLamp(object part, string typeName, int actionId, Dictionary<string, object> spec, Dictionary<string, string> resolvedAddresses, List<string> notes)
        {
            var All = GpProContext.All;
            bool isWordLamp = typeName.Equals("word_lamp", StringComparison.OrdinalIgnoreCase);
            bool isBitLamp = !isWordLamp && (typeName.Equals("bit_lamp", StringComparison.OrdinalIgnoreCase) || typeName.Equals("lamp", StringComparison.OrdinalIgnoreCase) || actionId == 4252);

            // Configure extended Switch sub-functions via tp.tq()
            if (!isBitLamp && !isWordLamp)
            {
                object tp = _ctx.BeoType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "tp").Invoke(part, null);
                object a85 = tp.GetType().GetMethod("tq", All).Invoke(tp, null);
                MethodInfo bjkM = a85.GetType().GetMethod("bjk", All) ?? a85.GetType().GetInterfaces().Select(i => i.GetMethod("bjk", All)).FirstOrDefault(m => m != null);
                MethodInfo ttM = tp.GetType().GetMethods(All).First(m => m.Name == "tt" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
                MethodInfo a3eB = _ctx.A3eType.GetMethods(All).First(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int));

                var enumer = (IEnumerator)a85;
                while (enumer.MoveNext())
                {
                    object aix = bjkM != null ? bjkM.Invoke(a85, null) : enumer.Current;
                    object a3eK = aix.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.A3eType).Invoke(aix, null);
                    int baseKey = (int)a3eB.Invoke(a3eK, null);
                    int cat = (int)ttM.Invoke(tp, new object[] { baseKey });

                    if (cat == 2) // bf2.ab.BitCategory
                    {
                        string act = (JsonUtil.GetString(spec, "action") ?? "momentary").Trim().ToLowerInvariant();
                        int actCode = act == "set" ? 0 : act == "reset" ? 1 : act == "reverse" || act == "toggle" ? 3 : act == "compare" ? 4 : 2; // Momentary=2
                        if (actionId != 0 || spec.ContainsKey("action")) _ctx.SetProp(part, 2, new[] { baseKey + 1 }, actCode); // BitAction
                        string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "bit_address");
                        if (!string.IsNullOrWhiteSpace(addr))
                            resolvedAddresses["bit_address"] = _ctx.SetAddressProp(part, 2, new[] { baseKey + 2 }, addr);
                    }
                    else if (cat == 14) // bf2.ab.WordCategory
                    {
                        string act = (JsonUtil.GetString(spec, "action") ?? "write").Trim().ToLowerInvariant();
                        if (!(new[] { "write", "add", "subtract", "sub" }).Contains(act))
                            throw new ArgumentException("Unknown word action.");
                        int actCode = act == "add" ? 1 : act == "write" ? 0 : 2;
                        if (actionId == 0 && !spec.ContainsKey("action"))
                            actCode = _ctx.ReadIntProp(part, 2, baseKey + 1) ?? -1;
                        if (actionId != 0 || spec.ContainsKey("action")) _ctx.SetProp(part, 2, new[] { baseKey + 1 }, actCode); // WordAction
                        string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
                        if (!string.IsNullOrWhiteSpace(addr))
                            resolvedAddresses["word_address"] = _ctx.SetAddressProp(part, 2, new[] { baseKey + 2 }, addr);
                        if ((actCode == 1 || actCode == 2) && (actionId != 0 || spec.ContainsKey("action") || spec.ContainsKey("base_address")))
                        {
                            string basis = JsonUtil.GetString(spec, "base_address") ?? addr;
                            if (string.IsNullOrWhiteSpace(basis))
                                throw new ArgumentException("Addition and subtraction require a base word.");
                            resolvedAddresses["base_address"] = _ctx.SetAddressProp(part, 2,
                                new[] { baseKey + (actCode == 1 ? 7 : 9) }, basis);
                        }
                        string fmt = (JsonUtil.GetString(spec, "data_format") ?? "dec").Trim().ToLowerInvariant();
                        // Arithmetic switches require Bin (3) or BCD (1). Dec (0) can serialize without a sub-function.
                        bool arithmetic = actCode == 1 || actCode == 2;
                        if (arithmetic && (fmt == "hex" || JsonUtil.GetInt(spec, "bit_length", 16) != 16))
                            throw new ArgumentException("Arithmetic supports 16-bit Bin or BCD only.");
                        int fmtCode = fmt == "bcd" ? 1 : arithmetic ? 3 : fmt == "hex" ? 2 : 0;
                        if (actionId != 0 || spec.ContainsKey("action") || spec.ContainsKey("data_format")) _ctx.SetProp(part, 2, new[] { baseKey + 4 }, fmtCode);
                        int bitLen = JsonUtil.GetInt(spec, "bit_length", 16);
                        if (actionId != 0 || spec.ContainsKey("bit_length")) _ctx.SetProp(part, 2, new[] { baseKey + 5 }, bitLen == 32 ? 1 : 0);
                        if (spec.ContainsKey("value") || spec.ContainsKey("constant"))
                        {
                            long val = JsonUtil.GetLong(spec, "value", JsonUtil.GetLong(spec, "constant", 0));
                            if (arithmetic && (val < 0 || val > (fmtCode == 1 ? 9999 : actCode == 1 ? 32767 : 32768)))
                                throw new ArgumentOutOfRangeException("value");
                            // Changing format resets the constant. Assign it last.
                            _ctx.SetProp(part, 2, new[] { baseKey + 3 }, val); // WordConstant
                        }

                    }
                    else if (cat == 28) // bf2.ab.GamenChgCategory
                    {
                        string act = (JsonUtil.GetString(spec, "action") ?? "change").Trim().ToLowerInvariant();
                        int actCode = act == "previous" || act == "back" || act == "return" ? 1 : 0; // GamenChg=0, RtnPrev=1
                        if (actionId != 0 || spec.ContainsKey("action")) _ctx.SetProp(part, 2, new[] { baseKey + 1 }, actCode);
                        int targetScr = JsonUtil.GetInt(spec, "target_screen", JsonUtil.GetInt(spec, "screen_number", 1));
                        if (actCode == 0 && (actionId != 0 || spec.ContainsKey("target_screen") || spec.ContainsKey("screen_number"))) _ctx.SetProp(part, 2, new[] { baseKey + 2 }, targetScr);
                    }
                    else if (cat == 35 && (actionId != 0 || spec.ContainsKey("special_action") || spec.ContainsKey("window_number") || spec.ContainsKey("alarm_action"))) // bf2.ab.SpecialCategory
                    {
                        string spAct = (JsonUtil.GetString(spec, "special_action") ?? "window").Trim().ToLowerInvariant();
                        int spCode = 0; // WindowDisp=0
                        switch (spAct)
                        {
                            case "window": case "popup": spCode = 0; break;
                            case "alarm": spCode = 1; break;
                            case "alarm_block": spCode = 24; break;
                            case "text_alarm": spCode = 2; break;
                            case "trend": case "historical_trend": spCode = 3; break;
                            case "sampling": spCode = 4; break;
                            case "reset": spCode = 16; break;
                            case "offline": spCode = 17; break;
                            case "security": spCode = 19; break;
                        }
                        _ctx.SetProp(part, 2, new[] { baseKey + 1 }, spCode);
                        if (spCode == 0)
                        {
                            int winNo = JsonUtil.GetInt(spec, "window_number", 1);
                            _ctx.SetProp(part, 2, new[] { baseKey + 2 }, winNo); // WindowDispNum
                        }
                        else if (spCode == 1)
                        {
                            int almAct = JsonUtil.GetInt(spec, "alarm_action", 4); // Clear=4, Confirm=2
                            _ctx.SetProp(part, 2, new[] { baseKey + 3 }, almAct);
                        }
                    }
                }
            }

            // Lamp feature (either standalone Lamp part OR BitSwitch with Lamp feedback)
            bool? lampEnabled = JsonUtil.GetNullableBool(spec, "lamp_enabled");
            string lampAddr = JsonUtil.GetString(spec, "lamp_address");
            if (isBitLamp || isWordLamp)
            {
                lampEnabled = true;
                if (string.IsNullOrWhiteSpace(lampAddr))
                    lampAddr = JsonUtil.GetString(spec, "address");
            }
            if (lampEnabled == false && string.IsNullOrWhiteSpace(lampAddr))
                _ctx.SetProp(part, 2, new[] { 310 }, false);
            if (lampEnabled == true || !string.IsNullOrWhiteSpace(lampAddr))
            {
                _ctx.SetProp(part, 2, new[] { 310 }, true); // bf2.l.LampFunc = 310
                if (isWordLamp)
                {
                    _ctx.SetProp(part, 2, new[] { 311 }, 1); // WordAddress = 1
                    if (!string.IsNullOrWhiteSpace(lampAddr))
                        resolvedAddresses["lamp_word_address"] = _ctx.SetAddressProp(part, 2, new[] { 320 }, lampAddr);
                }
                else
                {
                    _ctx.SetProp(part, 2, new[] { 311 }, 0); // BitAddress = 0
                    if (!string.IsNullOrWhiteSpace(lampAddr))
                        resolvedAddresses["lamp_bit_address"] = _ctx.SetAddressProp(part, 2, new[] { 314 }, lampAddr);
                }
            }

            // Interlock & Security on Switch/Lamp
            string interlock = JsonUtil.GetString(spec, "interlock_address");
            if (!string.IsNullOrWhiteSpace(interlock))
            {
                _ctx.SetProp(part, 2, new[] { 285 }, true); // InterLockAddrChk
                resolvedAddresses["interlock_address"] = _ctx.SetAddressProp(part, 2, new[] { 286 }, interlock);
            }
            var secLvl = JsonUtil.GetNullableInt(spec, "security_level");
            if (secLvl.HasValue && secLvl.Value > 0)
            {
                _ctx.SetProp(part, 2, new[] { 289 }, true); // SecurityFuncUse
                _ctx.SetProp(part, 2, new[] { 290 }, secLvl.Value);
            }

            bool hasLamp = _ctx.ReadBoolProp(part, 2, 310) == true;
            int visibleStates = hasLamp ? 2 : 1;
            bool paint = new[]{ "color", "color_off", "color_on", "colors", "frame_color", "border_color", "bg_color" }
                .Any(key => spec.ContainsKey(key));
            if (paint)
            {
                if (actionId == 0)
                    throw new ArgumentException("Do not replace existing artwork automatically.");
                if (hasLamp && (JsonUtil.GetStringList(spec, "colors").Count > 2 ||
                                JsonUtil.GetStringList(spec, "labels").Count > 2))
                    throw new ArgumentException("Only two-state graphics are supported.");
                UseColorPicture(part, isBitLamp || isWordLamp, visibleStates);
            }
            // Status Nameplates (State 0, State 1, ... via bf2.b() returning f[])
            var labels = JsonUtil.GetStringList(spec, "labels");
            string lblCommon = JsonUtil.GetString(spec, "label") ?? JsonUtil.GetString(spec, "text");
            string lblOff = JsonUtil.GetString(spec, "label_off") ?? (labels.Count > 0 ? labels[0] : lblCommon);
            string lblOn = JsonUtil.GetString(spec, "label_on") ?? (labels.Count > 1 ? labels[1] : lblOff);

            var bArrM = part.GetType().GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType.IsArray && m.ReturnType.GetElementType().Name == "f");
            if (bArrM != null && (lblOff != null || lblOn != null || labels.Count > 0))
            {
                Array fArr = (Array)bArrM.Invoke(part, null);
                for (int i = 0; i < fArr.Length; i++)
                {
                    var fItem = fArr.GetValue(i);
                    int gId = (int)fItem.GetType().GetMethod("g", All).Invoke(fItem, null);
                    int jState = (int)fItem.GetType().GetMethod("j", All).Invoke(fItem, null);
                    string txt = jState < labels.Count ? labels[jState] : (jState == 0 ? lblOff : (jState == 1 ? lblOn : lblCommon));
                    if (txt != null)
                        _ctx.SetProp(part, 2, new[] { gId, 0, 1 }, txt); // bfe -> ahe.DirectText
                }
            }

            // Status Colors (StatusColor00 = 840, stride = 8; PartsDispColor=+1, PartsDispBgColor=+3, PartsDispFrameColor=+4)
            var colorList = JsonUtil.GetStringList(spec, "colors");
            var cCommon = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color") ?? JsonUtil.GetString(spec, "bg_color"));
            var cOff = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color_off") ?? (colorList.Count > 0 ? colorList[0] : null)) ?? cCommon;
            var cOn = JsonUtil.ParseColor(JsonUtil.GetString(spec, "color_on") ?? (colorList.Count > 1 ? colorList[1] : null)) ?? cOff;
            var cFrame = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));

            int stateCount = visibleStates;
            for (int st = 0; st < stateCount; st++)
            {
                Color? sc = st < colorList.Count ? JsonUtil.ParseColor(colorList[st]) : (st == 0 ? cOff : (st == 1 ? cOn : null));
                int baseColorId = 840 + st * 8;
                if (sc.HasValue)
                {
                    _ctx.SetProp(part, 2, new[] { baseColorId + 1, 0 }, sc.Value);
                }
                if (cFrame.HasValue)
                {
                    _ctx.SetProp(part, 2, new[] { baseColorId + 4, 0 }, cFrame.Value);
                }
            }
        }

        private void ConfigureDataDisplay(object part, string typeName, int actionId, Dictionary<string, object> spec, Dictionary<string, string> resolvedAddresses, List<string> notes)
        {
            bool isChar = actionId == 4257 || typeName.Equals("text_display", StringComparison.OrdinalIgnoreCase) || typeName.Equals("string_display", StringComparison.OrdinalIgnoreCase);
            bool isDate = actionId == 4258 || typeName.Equals("datetime_display", StringComparison.OrdinalIgnoreCase) || typeName.Equals("clock", StringComparison.OrdinalIgnoreCase);

            if (isChar)
            {
                string addr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
                if (!string.IsNullOrWhiteSpace(addr))
                    resolvedAddresses["word_address"] = _ctx.SetAddressProp(part, 2, new[] { 58 }, addr); // BasicCharWordAddress_Addr=58
                var charCnt = JsonUtil.GetNullableInt(spec, "char_count") ?? JsonUtil.GetNullableInt(spec, "length");
                if (charCnt.HasValue && charCnt.Value > 0) _ctx.SetProp(part, 2, new[] { 151 }, charCnt.Value);

                bool allowInput = JsonUtil.GetBool(spec, "allow_input", false);
                if (allowInput)
                {
                    _ctx.SetProp(part, 2, new[] { 24 }, true);
                    _ctx.SetProp(part, 2, new[] { 219 }, JsonUtil.GetBool(spec, "popup_keyboard", true));
                }

                var fg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "fore_color"));
                if (fg.HasValue) _ctx.SetProp(part, 2, new[] { 193, 0 }, fg.Value);
                var bg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
                if (bg.HasValue) _ctx.SetProp(part, 2, new[] { 195, 0 }, bg.Value);
                var fr = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));
                if (fr.HasValue) _ctx.SetProp(part, 2, new[] { 198, 0 }, fr.Value);
                return;
            }

            if (isDate)
            {
                var showDate = JsonUtil.GetNullableBool(spec, "show_date");
                var showTime = JsonUtil.GetNullableBool(spec, "show_time");
                if (showDate.HasValue) _ctx.SetProp(part, 2, new[] { 77 }, showDate.Value);
                if (showTime.HasValue) _ctx.SetProp(part, 2, new[] { 80 }, showTime.Value);
                var df = JsonUtil.GetNullableInt(spec, "date_format");
                if (df.HasValue) _ctx.SetProp(part, 2, new[] { 78 }, df.Value);
                var tf = JsonUtil.GetNullableInt(spec, "time_format");
                if (tf.HasValue) _ctx.SetProp(part, 2, new[] { 81 }, tf.Value);
                var fg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "fore_color"));
                if (fg.HasValue) _ctx.SetProp(part, 2, new[] { 206, 0 }, fg.Value);
                var bg = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
                if (bg.HasValue) _ctx.SetProp(part, 2, new[] { 208, 0 }, bg.Value);
                var fr = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color"));
                if (fr.HasValue) _ctx.SetProp(part, 2, new[] { 211, 0 }, fr.Value);
                return;
            }

            // Numeric Display / Input (4255 / 4256)
            string dtype = (JsonUtil.GetString(spec, "data_type") ?? "").Trim().ToLowerInvariant();
            if (!string.IsNullOrEmpty(dtype))
            {
                // ok.aa: Dec16=5, Hex16=6, Oct16=7, BCD16=8, Bin16=9, Dec32=10, Hex32=11, Bin32=12, BCD32=13, Float32=14
                int aaVal = 5;
                switch (dtype)
                {
                    case "dec16": case "int16": case "uint16": case "word": aaVal = 5; break;
                    case "hex16": aaVal = 6; break;
                    case "bcd16": aaVal = 8; break;
                    case "bin16": aaVal = 9; break;
                    case "dec32": case "int32": case "uint32": case "dword": case "dint": aaVal = 10; break;
                    case "hex32": aaVal = 11; break;
                    case "bcd32": aaVal = 13; break;
                    case "float": case "float32": case "real": aaVal = 14; break;
                }
                try { _ctx.SetProp(part, 2, new[] { 50 }, aaVal); } catch { }
            }

            string numAddr = JsonUtil.GetString(spec, "address") ?? JsonUtil.GetString(spec, "word_address");
            if (!string.IsNullOrWhiteSpace(numAddr))
                resolvedAddresses["word_address"] = _ctx.SetAddressProp(part, 2, new[] { 25 }, numAddr); // BasicNumMonitorWordAddress_Addr=25

            var digits = JsonUtil.GetNullableInt(spec, "digits");
            if (digits.HasValue && digits.Value > 0) _ctx.SetProp(part, 2, new[] { 131 }, digits.Value);

            var decs = JsonUtil.GetNullableInt(spec, "decimal_places") ?? JsonUtil.GetNullableInt(spec, "decimals");
            if (decs.HasValue && decs.Value >= 0) _ctx.SetProp(part, 2, new[] { 133 }, decs.Value);

            var zeroSup = JsonUtil.GetNullableBool(spec, "zero_suppress");
            if (zeroSup.HasValue) _ctx.SetProp(part, 2, new[] { 137 }, zeroSup.Value);

            bool allowNumInput = JsonUtil.GetBool(spec, "allow_input", false);
            if (allowNumInput)
            {
                _ctx.SetProp(part, 2, new[] { 24 }, true); // BasicInputPermission2State_Chk
                _ctx.SetProp(part, 2, new[] { 219 }, JsonUtil.GetBool(spec, "popup_keyboard", true)); // InputPopUpKeyboard2State_Chk
                _ctx.SetProp(part, 2, new[] { 222 }, true); // InputValueDisp
                _ctx.SetProp(part, 2, new[] { 223 }, true); // InputRangeDisp
            }

            var minV = JsonUtil.GetNullableDouble(spec, "input_min") ?? JsonUtil.GetNullableDouble(spec, "min");
            var maxV = JsonUtil.GetNullableDouble(spec, "input_max") ?? JsonUtil.GetNullableDouble(spec, "max");
            if (minV.HasValue || maxV.HasValue)
            {
                try
                {
                    _ctx.SetProp(part, 2, new[] { 34 }, true); // BasicNumInputRange2State_Chk
                    if (minV.HasValue) _ctx.SetProp(part, 2, new[] { 44 }, minV.Value);
                    if (maxV.HasValue) _ctx.SetProp(part, 2, new[] { 46 }, maxV.Value);
                }
                catch { }
            }

            var secLvl = JsonUtil.GetNullableInt(spec, "security_level");
            if (secLvl.HasValue && secLvl.Value > 0)
            {
                _ctx.SetProp(part, 2, new[] { 237 }, true); // InputSecurityFuncUse_Chk
                _ctx.SetProp(part, 2, new[] { 238 }, secLvl.Value);
            }

            // Colors for Numeric Display (RangeNo00 = 252; Frame = 172)
            var frameC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "frame_color") ?? JsonUtil.GetString(spec, "border_color"));
            if (frameC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 172, 0 }, frameC.Value); } catch { } }
            // RangeNo00 sub-items: NumColor=+2, PlateColor=+4
            var textC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "text_color") ?? JsonUtil.GetString(spec, "fore_color"));
            if (textC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 254, 0 }, textC.Value); } catch { } }
            var bgC = JsonUtil.ParseColor(JsonUtil.GetString(spec, "bg_color") ?? JsonUtil.GetString(spec, "back_color"));
            if (bgC.HasValue) { try { _ctx.SetProp(part, 2, new[] { 256, 0 }, bgC.Value); } catch { } }
        }

        public List<object> EnumerateScreenParts(object qr)
        {
            var All = GpProContext.All;
            object children = qr.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.N1Type).Invoke(qr, null);
            var ba6M = children.GetType().GetMethod("ba6", All) ?? children.GetType().GetInterfaces().Select(i => i.GetMethod("ba6", All)).First(m => m != null);
            object sdEnum = ba6M.Invoke(children, null);
            MethodInfo sdCur = sdEnum.GetType().GetMethod("a21", All) ?? sdEnum.GetType().GetInterfaces().Select(i => i.GetMethod("a21", All)).FirstOrDefault(m => m != null);
            var list = new List<object>();
            var ienum = (IEnumerator)sdEnum;
            while (ienum.MoveNext())
            {
                list.Add(sdCur != null ? sdCur.Invoke(sdEnum, null) : ienum.Current);
            }
            return list;
        }

        public List<Dictionary<string, object>> InspectScreenParts(object gu, object qr)
        {
            var All = GpProContext.All;
            object b0 = _session.GetManager(gu, _ctx.A9dType);
            var parts = EnumerateScreenParts(qr);
            var result = new List<Dictionary<string, object>>();

            for (int i = 0; i < parts.Count; i++)
            {
                object p = parts[i];
                string cls = p.GetType().Name;
                var item = new Dictionary<string, object>
                {
                    ["index"] = i,
                    ["parts_id"] = ReadPartsId(p),
                    ["type"] = MapClassToFriendlyType(p),
                    ["native_class"] = cls,
                    ["x"] = _ctx.ReadFloatProp(p, 2, 2) ?? 0f,
                    ["y"] = _ctx.ReadFloatProp(p, 2, 3) ?? 0f,
                    ["width"] = _ctx.ReadFloatProp(p, 2, 4) ?? 0f,
                    ["height"] = _ctx.ReadFloatProp(p, 2, 5) ?? 0f,
                    ["comment"] = _ctx.ReadStringProp(p, 2, 8) ?? ""
                };

                var addrs = new Dictionary<string, string>();
                if (cls == "a05")
                {
                    item["indexed"] = _ctx.ReadBoolProp(p, 2, 31);
                    item["text_ref"] = _ctx.ReadStringProp(p, 2, 32, 0);
                    item["text"] = _ctx.ReadStringProp(p, 2, 32, 1) ?? "";
                }
                else if (cls == "bf2")
                {
                    item["sw"] = _ctx.ReadBoolProp(p, 2, 281);
                    item["lamp"] = _ctx.ReadBoolProp(p, 2, 310);
                    item["lamp_mode"] = _ctx.ReadIntProp(p, 2, 311);
                    item["lamp_bit_count"] = _ctx.ReadIntProp(p, 2, 313);
                    item["lamp_word_count"] = _ctx.ReadIntProp(p, 2, 319);
                    int states = _ctx.ReadBoolProp(p, 2, 310) == true ? 2 : 1;
                    for (int st = 0; st < states; st++)
                    {
                        var graphic = PictureName(p, st);
                        if (!String.IsNullOrEmpty(graphic)) item["artwork_" + st] = graphic;
                        var fill = _ctx.ReadColorProp(p, 2, 841 + st * 8, 0);
                        var border = _ctx.ReadColorProp(p, 2, 844 + st * 8, 0);
                        if (fill.HasValue) item["fill_" + st] = JsonUtil.FormatColor(fill.Value);
                        if (border.HasValue) item["frame_" + st] = JsonUtil.FormatColor(border.Value);
                    }
                    // Inspect switch sub-functions & lamp addresses & labels
                    try
                    {
                        object tp = _ctx.BeoType.GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType.Name == "tp").Invoke(p, null);
                        object a85 = tp.GetType().GetMethod("tq", All).Invoke(tp, null);
                        MethodInfo bjkM = a85.GetType().GetMethod("bjk", All) ?? a85.GetType().GetInterfaces().Select(x => x.GetMethod("bjk", All)).FirstOrDefault(m => m != null);
                        MethodInfo ttM = tp.GetType().GetMethods(All).First(m => m.Name == "tt" && m.GetParameters().Length == 1 && m.GetParameters()[0].ParameterType == typeof(int));
                        MethodInfo a3eB = _ctx.A3eType.GetMethods(All).First(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType == typeof(int));
                        var en = (IEnumerator)a85;
                        while (en.MoveNext())
                        {
                            object aix = bjkM != null ? bjkM.Invoke(a85, null) : en.Current;
                            object a3eK = aix.GetType().GetMethods(All).First(m => m.GetParameters().Length == 0 && m.ReturnType == _ctx.A3eType).Invoke(aix, null);
                            int baseKey = (int)a3eB.Invoke(a3eK, null);
                            int cat = (int)ttM.Invoke(tp, new object[] { baseKey });
                            item["actions"] = JsonUtil.GetInt(item, "actions", 0) + 1;
                            item["action_path"] = baseKey;
                            if (cat == 2)
                            {
                                item["bit_action_code"] = _ctx.ReadIntProp(p, 2, baseKey + 1);
                                TryAddAddr(addrs, "bit_address", b0, _ctx.GetProp(p, 2, baseKey + 2));
                            }
                            else if (cat == 14)
                            {
                                var action = _ctx.ReadIntProp(p, 2, baseKey + 1);
                                item["word_action_code"] = action;
                                item["word_constant"] = _ctx.ReadIntProp(p, 2, baseKey + 3);
                                item["word_format"] = _ctx.ReadIntProp(p, 2, baseKey + 4);
                                item["word_length_code"] = _ctx.ReadIntProp(p, 2, baseKey + 5);
                                TryAddAddr(addrs, "word_address", b0, _ctx.GetProp(p, 2, baseKey + 2));
                                if (action == 1 || action == 2)
                                    TryAddAddr(addrs, "base_address", b0, _ctx.GetProp(p, 2, baseKey + (action == 1 ? 7 : 9)));
                            }
                            else if (cat == 28) item["target_screen"] = _ctx.ReadIntProp(p, 2, baseKey + 2) ?? 1;
                        }
                        if (_ctx.ReadBoolProp(p, 2, 285) == true)
                            TryAddAddr(addrs, "interlock_address", b0, _ctx.GetProp(p, 2, 286));
                        if (_ctx.ReadBoolProp(p, 2, 310) == true)
                        {
                            int? mode = _ctx.ReadIntProp(p, 2, 311);
                            if (mode == 0)
                            {
                                TryAddAddr(addrs, "lamp_bit_address", b0, _ctx.GetProp(p, 2, 314));
                                for (int slot = 2; slot <= 4; slot++)
                                    TryAddAddr(addrs, "lamp_bit_address_" + slot, b0, _ctx.GetProp(p, 2, 313 + slot));
                            }
                            else if (mode == 1)
                                TryAddAddr(addrs, "lamp_word_address", b0, _ctx.GetProp(p, 2, 320));
                            else throw new InvalidOperationException("Unknown lamp mode");
                        }
                        var bArrM = p.GetType().GetMethods(All).FirstOrDefault(m => !m.IsStatic && m.Name == "b" && m.GetParameters().Length == 0 && m.ReturnType.IsArray && m.ReturnType.GetElementType().Name == "f");
                        if (bArrM != null)
                        {
                            Array fArr = (Array)bArrM.Invoke(p, null);
                            var lbls = new List<string>();
                            var labelPaths = new List<int>();
                            var labelRefs = new List<string>();
                            for (int k = 0; k < fArr.Length; k++)
                            {
                                int gId = (int)fArr.GetValue(k).GetType().GetMethod("g", All).Invoke(fArr.GetValue(k), null);
                                labelPaths.Add(gId);
                                labelRefs.Add(_ctx.ReadStringProp(p, 2, gId, 0, 0));
                                lbls.Add(_ctx.ReadStringProp(p, 2, gId, 0, 1) ?? "");
                            }
                            item["labels"] = lbls;
                            item["label_paths"] = labelPaths;
                            item["label_refs"] = labelRefs;
                        }
                    }
                    catch (Exception) { item["unreadable"] = true; }
                }
                else if (cls == "ok")
                {
                    TryAddAddr(addrs, "word_address", b0, _ctx.GetProp(p, 2, 25));
                    TryAddAddr(addrs, "char_address", b0, _ctx.GetProp(p, 2, 58));
                    item["data_code"] = _ctx.ReadIntProp(p, 2, 50);
                    item["address_type"] = _ctx.ReadIntProp(p, 2, 26);
                    item["allow_input"] = _ctx.ReadBoolProp(p, 2, 24) ?? false;
                    item["digits"] = _ctx.ReadIntProp(p, 2, 131) ?? 0;
                    item["decimal_places"] = _ctx.ReadIntProp(p, 2, 133) ?? 0;
                }
                else if (cls == "aoo")
                {
                    TryAddAddr(addrs, "monitor_address", b0, _ctx.GetProp(p, 2, 39));
                }
                else if (cls == "a9i")
                {
                    item["alarm_block"] = (_ctx.ReadIntProp(p, 2, 69) ?? 0) + 1;
                    item["alarm_mode"] = _ctx.ReadIntProp(p, 2, 67) ?? 0;
                }
                else if (cls == "bon")
                {
                    item["sampling_group"] = _ctx.ReadIntProp(p, 2, 59) ?? 1;
                }
                else if (cls == "ax1")
                {
                    item["window_number"] = _ctx.ReadIntProp(p, 2, 22) ?? 1;
                    TryAddAddr(addrs, "window_bit_address", b0, _ctx.GetProp(p, 2, 26)); TryAddAddr(addrs, "window_word_address", b0, _ctx.GetProp(p, 2, 23));
                }

                if (addrs.Count > 0) item["addresses"] = addrs;
                result.Add(item);
            }
            return result;
        }

        public string ReadPartsId(object part)
        {
            try
            {
                object px = _ctx.GetPxM.Invoke(part, null);
                return px?.ToString() ?? "";
            }
            catch { return ""; }
        }

        private void TryAddAddr(Dictionary<string, string> addrs, string key, object b0, object aleObj)
        {
            if (aleObj == null || !_ctx.AleType.IsInstanceOfType(aleObj)) return;
            string s = _ctx.FormatAle(b0, aleObj);
            if (!string.IsNullOrWhiteSpace(s) && s.Trim('-').Length>0) addrs[key] = s;
        }

        private static string MapClassToFriendlyType(object part)
        {
            switch (part.GetType().Name)
            {
                case "a05": return "text";
                case "a4o": return "rectangle";
                case "bj2": return "circle";
                case "ajm": return "line";
                case "bf2": return "switch_lamp";
                case "ok": return "data_display";
                case "aoo": return "bar_graph";
                case "bon": return "historical_trend";
                case "a9i": return "alarm_display";
                case "ge": return "text_alarm";
                case "cn": return "message_display";
                case "ax1": return "window_call";
                case "ail": return "group";
                default: return part.GetType().Name;
            }
        }
    }
}
