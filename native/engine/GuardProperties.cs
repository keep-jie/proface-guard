using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;
using Row = System.Collections.Generic.Dictionary<string, object>;

namespace ProfaceGppro.Worker
{
    internal sealed partial class GpProEngine
    {
        // No arbitrary property paths. Do not replace stock or user graphics.
        private bool PatchProperty(object part, Row info, string type, string field, string from, string to)
        {
            int bound = field == "x" ? 2 : field == "y" ? 3 : field == "width" ? 4 : field == "height" ? 5 : 0;
            bool fill = field == "fill_0" || field == "fill_1";
            bool frame = field == "frame_0" || field == "frame_1";
            if (bound == 0 && !fill && !frame && field != "word_constant" && field != "word_action_code")
                return false;
            if (!info.ContainsKey(field) || JsonUtil.GetString(info, field) != from)
                throw new InvalidDataException("Stale or missing component property.");
            if (bound != 0)
            {
                bool movable = type == "switch_lamp" || type == "data_display" || type == "text";
                if (!movable || (bound > 3 && type != "switch_lamp") ||
                    !Int32.TryParse(to, NumberStyles.None, CultureInfo.InvariantCulture, out int pixels) ||
                    pixels < (bound > 3 ? 8 : 0) || pixels > 65535)
                    throw new InvalidDataException("Invalid bounds.");
                _ctx.SetProp(part, 2, new[] { bound }, (float)pixels);
                return true;
            }
            if (type != "switch_lamp") throw new InvalidDataException("Expected a switch or a lamp.");
            if (fill || frame)
            {
                int state = field.EndsWith("_1", StringComparison.Ordinal) ? 1 : 0;
                string graphic = JsonUtil.GetString(info, "artwork_" + state);
                string suffix = state == 0 ? "_OFF" : "_ON";
                if ((graphic != "SW_PL001" + suffix && graphic != "LM_PL202" + suffix) ||
                    (state == 1 && !JsonUtil.GetBool(info, "lamp")) || !Regex.IsMatch(to, "^#[0-9A-F]{6}$"))
                    throw new InvalidDataException("Unknown lamp state or malformed RGB.");
                var color = JsonUtil.ParseColor(to);
                if (!color.HasValue) throw new InvalidDataException("Invalid RGB.");
                _ctx.SetProp(part, 2, new[] { (fill ? 841 : 844) + state * 8, 0 }, color.Value);
                return true;
            }

            int key = JsonUtil.GetInt(info, "action_path", 0);
            int action = JsonUtil.GetInt(info, "word_action_code", -1);
            int format = JsonUtil.GetInt(info, "word_format", -1);
            if (key <= 0 || JsonUtil.GetInt(info, "actions", 0) != 1 ||
                JsonUtil.GetInt(info, "word_length_code", -1) != 0 ||
                !((action == 0 && format == 0) || ((action == 1 || action == 2) && format == 3)) ||
                !Int32.TryParse(to, NumberStyles.None, CultureInfo.InvariantCulture, out int value) ||
                value < 0 || value > 32767)
                throw new InvalidDataException("Expected a simple 16-bit binary step or decimal preset.");
            if (field == "word_constant")
            {
                _ctx.SetProp(part, 2, new[] { key + 3 }, (long)value);
                return true;
            }

            var addresses = (Dictionary<string, string>)info["addresses"];
            if (action == 0 || (value != 1 && value != 2) || !addresses.ContainsKey("base_address"))
                throw new InvalidDataException("Only add/subtract reversal is supported.");
            // The two operations use separate base slots. Carry the reviewed basis,
            // destination and constant over explicitly. The caller compares the whole page.
            _ctx.SetProp(part, 2, new[] { key + 1 }, value);
            _ctx.SetAddressProp(part, 2, new[] { key + 2 }, addresses["word_address"]);
            _ctx.SetAddressProp(part, 2, new[] { key + (value == 1 ? 7 : 9) }, addresses["base_address"]);
            _ctx.SetProp(part, 2, new[] { key + 4 }, 3);
            _ctx.SetProp(part, 2, new[] { key + 5 }, 0);
            _ctx.SetProp(part, 2, new[] { key + 3 }, JsonUtil.GetLong(info, "word_constant"));
            return true;
        }
    }
}
