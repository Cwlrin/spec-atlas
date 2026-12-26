"""最小 JSON Schema 校验器：只实现本项目 schema 用到的关键字。

本机没有 jsonschema 依赖，这里按需实现一个子集，避免为了几个关键字引入第三方包。
支持的关键字见 SUPPORTED_KEYWORDS；schema 里出现未实现的关键字会直接报错，
不允许「写了但静默不生效」。

另有几层不在 schema 里的检查，因为它们跨字段或依赖目录布局：
- location_errors：spec / revision / block 必须与所在目录名、文件名一致；
- coverage_errors：每个地址必须恰好被一条定义覆盖，保留区也要显式写出来；
- checksum_errors：校验和规则必须与字节布局自洽（区间不越界、不覆盖自身、
  目标字节确实声明了这条规则）；
- table_errors：字段引用的表必须在该修订版的表登记里，登记的表也要有出处；
- table_file_errors：表登记与 tables/ 下的表文件必须互相说得出话（收录了的要有
  文件，标为待补的不能有文件），行的格数必须等于列数。
每个问题都带上地址，构建失败时才能定位到具体字节。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "data"
DEFAULT_SCHEMA = ROOT / "schema"
REGISTER_SCHEMA = "register-block.schema.json"
TABLES_SCHEMA = "tables.schema.json"
TABLE_SCHEMA = "table.schema.json"
TABLES_FILE = "table-registry.json"
# 表文件藏在 tables/ 下多一层目录：一个修订版有几十张表，平铺会淹没寄存器块。
TABLE_DIR = "tables"
TABLE_PREFIX = "table-"

# 文档种类只有一处定义：加新种类时改这张表，不要在各处复制判断。
DOCUMENT_SCHEMAS = {TABLES_FILE: TABLES_SCHEMA}
DEFAULT_SCHEMA_FILE = REGISTER_SCHEMA


def document_kind(path):
    """文件在 <spec>/rev-<x.y>/ 下叫什么，就决定了它是什么文档。"""
    return Path(path).name


def is_registry(path):
    """这个文件是不是表登记（与寄存器块共用一层目录）。"""
    return document_kind(path) in DOCUMENT_SCHEMAS


def is_table_file(path):
    """tables/table-<表号>.json 这种表文件。"""
    path = Path(path)
    return path.parent.name == TABLE_DIR and path.name.startswith(TABLE_PREFIX)


def table_number_of(path):
    """table-5-1.json -> 5-1。"""
    stem = Path(path).stem
    return stem[len(TABLE_PREFIX):] if stem.startswith(TABLE_PREFIX) else stem

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

SUPPORTED_KEYWORDS = frozenset(
    {
        "$schema",
        "$id",
        "$ref",
        "title",
        "type",
        "required",
        "properties",
        "additionalProperties",
        "definitions",
        "items",
        "minItems",
        "maxItems",
        "enum",
        "pattern",
        "minimum",
        "maximum",
        "minLength",
    }
)


def _json_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _matches_type(value, expected):
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "string":
        return isinstance(value, str)
    if expected == "null":
        return value is None
    raise ValueError("schema 里出现未支持的类型: %r" % (expected,))


def _resolve_ref(root_schema, ref):
    if not ref.startswith("#/"):
        raise ValueError("只支持文档内 $ref，收到: %r" % (ref,))
    node = root_schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        node = node[part]
    return node


def unsupported_keywords(schema, path="#"):
    """递归找出 schema 里未实现的关键字，返回错误列表。"""
    errors = []
    if not isinstance(schema, dict):
        return errors
    for key, value in schema.items():
        if key not in SUPPORTED_KEYWORDS:
            errors.append("%s: schema 用了未实现的关键字 %r" % (path, key))
            continue
        if key in ("properties", "definitions") and isinstance(value, dict):
            for name, sub_schema in value.items():
                errors.extend(unsupported_keywords(sub_schema, "%s/%s" % (path, name)))
        elif key == "items":
            errors.extend(unsupported_keywords(value, "%s/items" % (path,)))
    return errors


def validate(instance, schema, root_schema=None, path="$"):
    """返回错误信息列表；空列表表示通过。"""
    if root_schema is None:
        root_schema = schema
    if "$ref" in schema:
        return validate(instance, _resolve_ref(root_schema, schema["$ref"]), root_schema, path)

    errors = []

    if "type" in schema and not _matches_type(instance, schema["type"]):
        return ["%s: 期望 %s，实际是 %s" % (path, schema["type"], _json_type(instance))]

    if "enum" in schema and not any(
        _matches_type(instance, "string") == _matches_type(value, "string") and instance == value
        for value in schema["enum"]
    ):
        errors.append("%s: 取值 %r 不在 %r 中" % (path, instance, schema["enum"]))

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            errors.append("%s: 长度 %d 小于 %d" % (path, len(instance), schema["minLength"]))
        if "pattern" in schema and not re.search(schema["pattern"], instance):
            errors.append("%s: 取值 %r 不匹配 %s" % (path, instance, schema["pattern"]))

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            errors.append("%s: %r 小于 %s" % (path, instance, schema["minimum"]))
        if "maximum" in schema and instance > schema["maximum"]:
            errors.append("%s: %r 大于 %s" % (path, instance, schema["maximum"]))

    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errors.append("%s: 缺少必填字段 %r" % (path, key))
        properties = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in sorted(instance):
                if key not in properties:
                    errors.append("%s: 未声明的字段 %r" % (path, key))
        for key, sub_schema in properties.items():
            if key in instance:
                errors.extend(
                    validate(instance[key], sub_schema, root_schema, "%s.%s" % (path, key))
                )

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            errors.append("%s: 元素数 %d 小于 %d" % (path, len(instance), schema["minItems"]))
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            errors.append("%s: 元素数 %d 大于 %d" % (path, len(instance), schema["maxItems"]))
        if "items" in schema:
            for index, item in enumerate(instance):
                errors.extend(
                    validate(item, schema["items"], root_schema, "%s[%d]" % (path, index))
                )

    return errors


def schema_for(data_file, data_dir, schema_dir):
    """按文件在目录里的位置决定用哪份 schema。

    <spec>/rev-<x.y>/<block>.json -> register-block；
    同名目录下的 table-registry.json -> tables；
    <spec>/rev-<x.y>/tables/table-<表号>.json -> table。
    """
    parts = Path(data_file).relative_to(data_dir).parts
    if is_table_file(data_file):
        if len(parts) != 4:
            raise ValueError(
                "位置不对：表文件必须是 <spec>/rev-<x.y>/tables/table-<表号>.json，实际是 %s"
                % ("/".join(parts),)
            )
        return Path(schema_dir) / TABLE_SCHEMA
    if len(parts) != 3:
        raise ValueError(
            "位置不对：期望 <spec>/rev-<x.y>/<文件名>.json，实际是 %s" % ("/".join(parts),)
        )
    return Path(schema_dir) / DOCUMENT_SCHEMAS.get(
        document_kind(data_file), DEFAULT_SCHEMA_FILE
    )


def location_errors(document, file_path, data_dir):
    """schema 管形状，这里管「内容与所在位置对得上」。"""
    parts = Path(file_path).relative_to(data_dir).parts
    if is_table_file(file_path):
        # tables/ 里多一层，spec 与修订版目录仍是最外面两层。
        spec_dir, revision_dir, _tables, filename = parts
    else:
        spec_dir, revision_dir, filename = parts
    expected_revision = revision_dir[4:] if revision_dir.startswith("rev-") else revision_dir
    errors = []
    if document.get("spec") != spec_dir:
        errors.append("spec 字段 %r 与目录名 %r 不一致" % (document.get("spec"), spec_dir))
    if document.get("revision") != expected_revision:
        errors.append(
            "revision 字段 %r 与目录名 %r 不一致" % (document.get("revision"), revision_dir)
        )
    if is_registry(file_path):
        return errors
    if is_table_file(file_path):
        expected = table_number_of(file_path)
        if document.get("number") != expected:
            errors.append(
                "number 字段 %r 与文件名 %r 不一致" % (document.get("number"), filename)
            )
        return errors
    if document.get("block") != Path(filename).stem:
        errors.append(
            "block 字段 %r 与文件名 %r 不一致" % (document.get("block"), filename)
        )
    return errors


def _covered(document):
    """展开成长度表：{地址: (条目下标, 条目内偏移)}。"""
    covered = {}
    overlaps = []
    for index, byte in enumerate(document.get("bytes", [])):
        if not isinstance(byte, dict):
            continue
        address = byte.get("address")
        if not isinstance(address, int):
            continue
        for offset in range(byte.get("length", 1)):
            key = address + offset
            if key in covered:
                overlaps.append((key, covered[key][0], index))
            else:
                covered[key] = (index, offset)
    return covered, overlaps


def _ranges(addresses):
    """[1,2,3,6] -> '1-3, 6'，报错时比逐个列可读。"""
    ordered = sorted(addresses)
    spans = []
    for address in ordered:
        if spans and address == spans[-1][1] + 1:
            spans[-1][1] = address
        else:
            spans.append([address, address])
    return ", ".join(
        "%d" % start if start == end else "%d-%d" % (start, end) for start, end in spans
    )


def coverage_errors(document):
    """每个地址恰好一条定义：缺一条要报，重叠也要报。"""
    errors = []
    size = document.get("size", 0)
    covered, overlaps = _covered(document)
    for address, first, second in overlaps:
        errors.append(
            "地址 %d 被 bytes[%d] 与 bytes[%d] 重复覆盖" % (address, first, second)
        )
    missing = [address for address in range(size) if address not in covered]
    if missing:
        errors.append(
            "地址 %s 没有任何定义（块大小 %d，缺 %d 个字节）"
            % (_ranges(missing), size, len(missing))
        )
    beyond = sorted(address for address in covered if address >= size)
    if beyond:
        errors.append("地址 %s 超出块大小 %d" % (_ranges(beyond), size))

    sections = document.get("sections", [])
    for index, section in enumerate(sections):
        start, end = section.get("start"), section.get("end")
        if isinstance(start, int) and isinstance(end, int) and start > end:
            errors.append("sections[%d]: 起点 %d 大于终点 %d" % (index, start, end))

    # 分组要么不写（单块字段的简单数据），要么把 0..size-1 完整分掉且不重叠：
    # 半截的分组会让字段页上的「所属分组」时有时无。
    if sections:
        spans = []
        for index, section in enumerate(sections):
            start, end = section.get("start"), section.get("end")
            if not all(isinstance(value, int) for value in (start, end)):
                continue
            for other_start, other_end, other_index in spans:
                if start <= other_end and other_start <= end:
                    errors.append(
                        "sections[%d] 的区间 %d-%d 与 sections[%d] 的 %d-%d 重叠"
                        % (index, start, end, other_index, other_start, other_end)
                    )
            spans.append((start, end, index))
        claimed = set()
        for start, end, _index in spans:
            claimed.update(range(start, end + 1))
        unclaimed = [address for address in range(size) if address not in claimed]
        if unclaimed:
            errors.append(
                "分组没有覆盖地址 %s（块大小 %d）" % (_ranges(unclaimed), size)
            )
    return errors


def checksum_errors(document):
    """校验和规则要和字节布局自洽，否则求和永远对不上。"""
    errors = []
    size = document.get("size", 0)
    rules = document.get("checksums", [])
    by_target = {}
    for index, rule in enumerate(rules):
        start, end, target = rule.get("start"), rule.get("end"), rule.get("target")
        if not all(isinstance(value, int) for value in (start, end, target)):
            continue
        if start > end:
            errors.append("checksums[%d]: 求和区间 %d-%d 起点大于终点" % (index, start, end))
        if target >= size or end >= size:
            errors.append(
                "校验和 %r 越界：区间 %d-%d、目标字节 %d，块大小 %d"
                % (rule.get("id"), start, end, target, size)
            )
        if start <= target <= end:
            errors.append(
                "校验和 %r 的求和区间 %d-%d 包含了目标字节 %d，求和自指"
                % (rule.get("id"), start, end, target)
            )
        by_target[target] = rule.get("id")
        for other in rules[:index]:
            o_start, o_end = other.get("start"), other.get("end")
            if not all(isinstance(value, int) for value in (o_start, o_end)):
                continue
            if start <= o_end and o_start <= end:
                errors.append(
                    "校验和 %r 的区间 %d-%d 与 %r 的区间 %d-%d 重叠"
                    % (rule.get("id"), start, end, other.get("id"), o_start, o_end)
                )

    covered, _ = _covered(document)
    for address in sorted(by_target):
        if address not in covered:
            errors.append("校验和目标字节 %d 没有对应的字节定义" % (address,))

    for index, byte in enumerate(document.get("bytes", [])):
        if not isinstance(byte, dict) or "checksumFor" not in byte:
            continue
        rule_id = byte["checksumFor"]
        if rule_id not in [rule.get("id") for rule in rules]:
            errors.append(
                "bytes[%d]（地址 %r）声明 checksumFor %r，但没有这条校验和规则"
                % (index, byte.get("address"), rule_id)
            )
            continue
        rule = next(rule for rule in rules if rule.get("id") == rule_id)
        if rule.get("target") != byte.get("address"):
            errors.append(
                "bytes[%d]（地址 %r）声明为校验和 %r 的目标，但规则指向字节 %r"
                % (index, byte.get("address"), rule_id, rule.get("target"))
            )
    return errors


def bit_errors(document):
    """位域只在单字节字段上成立，且一位只能有一条解释。"""
    errors = []
    for index, byte in enumerate(document.get("bytes", [])):
        if not isinstance(byte, dict) or "bits" not in byte:
            continue
        if byte.get("length", 1) != 1:
            errors.append(
                "bytes[%d]（地址 %r）长 %r 字节，不能写位域"
                % (index, byte.get("address"), byte.get("length", 1))
            )
        seen = {}
        for position, bit in enumerate(byte.get("bits", [])):
            if not isinstance(bit, dict):
                continue
            number = bit.get("bit")
            if number in seen:
                errors.append(
                    "地址 %r 的比特 %r 重复出现在 bits[%d] 与 bits[%d]"
                    % (byte.get("address"), number, seen[number], position)
                )
            else:
                seen[number] = position
        claimed = set()
        for bit in byte["bits"]:
            if "group" not in bit:
                continue
            high, low = bit["bit"], bit["group"]["low"]
            span = set(range(low, high + 1))
            if (low >= high or not span.issubset(seen) or span & claimed
                    or any(byte["bits"][seen[n]].get("reserved") for n in span)):
                errors.append("地址 %s 的组合位 %s-%s 范围无效、重叠或包含保留位"
                              % (byte["address"], high, low))
            claimed.update(span)
    return errors


def table_errors(document, registry):
    """字段引用的表必须在表登记里；登记的表也要真的出现在规范里。"""
    errors = []
    if registry is None:
        for index, byte in enumerate(document.get("bytes", [])):
            if isinstance(byte, dict) and byte.get("tableRefs"):
                errors.append(
                    "bytes[%d]（地址 %r）引用了表 %r，但本修订版没有 table-registry.json"
                    % (index, byte.get("address"), byte["tableRefs"])
                )
        return errors
    for table in registry.get("tables", []):
        if not table.get("groups") or table.get("generatedFrom") != document.get("block"):
            continue
        number = table["number"]
        source = sorted(
            address
            for byte in document["bytes"] if number in byte.get("tableRefs", [])
            for address in range(byte["address"], byte["address"] + byte.get("length", 1))
        )
        layout = [
            address for group in table["groups"] for row in group["ranges"]
            for address in range(row["start"], row["end"] + 1)
        ]
        if layout != source:
            errors.append("表 %s 的分组范围与来源字段覆盖不一致" % number)
    known = {table.get("number") for table in registry.get("tables", [])}
    for index, byte in enumerate(document.get("bytes", [])):
        if not isinstance(byte, dict):
            continue
        for number in byte.get("tableRefs", []):
            if number not in known:
                errors.append(
                    "bytes[%d]（地址 %r）引用了表 %s，但表登记里没有这张表"
                    % (index, byte.get("address"), number)
                )
    return errors


def registry_errors(registry, block_names):
    """表登记自身：表号唯一、generatedFrom 指向真的数据块。"""
    errors = []
    seen = {}
    for index, table in enumerate(registry.get("tables", [])):
        if not isinstance(table, dict):
            continue
        number = table.get("number")
        if number in seen:
            errors.append(
                "tables[%d]: 表号 %r 与 tables[%d] 重复" % (index, number, seen[number])
            )
        else:
            seen[number] = index
        source = table.get("generatedFrom")
        if source and source not in block_names:
            # 数据块还没收录（例如 A2h 在 #6）：允许，但站点上必须还能标成待补，
            # 所以这里只接受 pending，不接受 collected。
            if table.get("status") != "pending":
                errors.append(
                    "tables[%d]: 表 %r 声明由 %r 生成，但没有这个数据块，因此不能标为 %r"
                    % (index, number, source, table.get("status"))
                )
        if "groups" in table:
            if table.get("generatedFilter") != "tableRefs":
                errors.append("表 %s 的分组必须从 tableRefs 生成" % number)
            cursor = None
            categories = set()
            for group in table["groups"]:
                if group["category"] in categories:
                    errors.append("表 %s 分组类别重复" % number)
                categories.add(group["category"])
                for row in group["ranges"]:
                    if row["start"] > row["end"] or (cursor is not None and row["start"] != cursor):
                        errors.append("表 %s 分组地址倒置、缺失或重叠" % number)
                    cursor = row["end"] + 1
        if table.get("status") == "generated" and not source:
            errors.append("tables[%d]: 表 %r 标为 generated，但没写 generatedFrom" % (index, number))
        if table.get("generatedFilter") and table.get("status") != "generated":
            errors.append("tables[%d]: 表 %r 只有 generated 状态可使用 generatedFilter" % (index, number))
        # 待补必须给出原因：索引上「为什么点不开」要有一句可读的话可显示（#5）。
        # 只要求「有」不够——空对象或缺一版语言同样会让页面无话可说。
        if table.get("status") == "pending":
            reason = table.get("pendingReason")
            if not isinstance(reason, dict):
                errors.append(
                    "tables[%d]: 表 %r 标为 pending，但没写 pendingReason，"
                    "索引上就说不清为什么不收录" % (index, number)
                )
            else:
                for lang in ("zh", "en"):
                    text = reason.get(lang)
                    if not isinstance(text, str) or not text.strip():
                        errors.append(
                            "tables[%d]: 表 %r 的 pendingReason 缺少 %s 版"
                            % (index, number, lang)
                        )
    return errors


def encoding_errors(document):
    """解码所依赖的表元数据必须与字段宽度和校准区布局一致。"""
    if (document.get("spec"), document.get("revision")) != ("sff-8472", "12.4"):
        return []
    number = document.get("number")
    if number == "9-6":
        mapping = document.get("calibrationMap")
        if not mapping:
            return ["表 9-6 缺少 calibrationMap"]
        linear = mapping["linear"]
        errors = []
        if len({item["quantity"] for item in linear}) != len(linear):
            errors.append("calibrationMap.linear: 校准量不能重复")
        starts = [item[key] for item in linear for key in ("slope", "offset")]
        if sorted(starts) != list(range(76, 92, 2)):
            errors.append("calibrationMap.linear: 斜率与偏移量必须完整覆盖字节 76-91")
        if mapping["rxPowerCoefficients"] != list(range(56, 76, 4)):
            errors.append("calibrationMap.rxPowerCoefficients: 系数必须按四次至零次顺序覆盖字节 56-75")
        return errors
    kinds = {
        "9-1": "signed-twos-complement",
        "9-3": "signed-twos-complement",
        "9-7": "unsigned-fixed",
        "9-8": "signed-twos-complement",
        "9-9": "ieee754-binary32",
    }
    if number not in kinds:
        return []
    fmt = document.get("format", {})
    if fmt.get("kind") != kinds[number] or fmt.get("widthBits") != (32 if number == "9-9" else 16):
        return [f"表 {number} 的 format 类型或位宽不匹配"]
    if number in ("9-1", "9-3") and "lsb" not in fmt:
        return [f"表 {number} 缺少 format.lsb"]
    return []


def table_file_errors(document):
    """一张表自身：行的格数必须等于列数，否则渲染时列会错位。

    group 行是一句跨列的标题行（表 4-1 的粗体分组），它只带一格；
    plain 行必须是完整的列数，缺格或多格都说明抄漏了。
    """
    errors = encoding_errors(document)
    columns = document.get("columns")
    width = len(columns) if isinstance(columns, list) else 0
    format_data = document.get("format")
    if format_data:
        kind = format_data.get("kind")
        bits = format_data.get("widthBits")
        if kind == "unsigned-fixed" and not 0 <= format_data.get("fractionBits", -1) < bits:
            errors.append("format.fractionBits: unsigned-fixed 格式必须给出小于 widthBits 的小数位数")
        if kind == "ieee754-binary32" and bits != 32:
            errors.append("format.widthBits: ieee754-binary32 必须为 32 位")
        if "lsb" in format_data and format_data["lsb"] <= 0:
            errors.append("format.lsb: 必须为正数")
    for index, section in enumerate(document.get("sections", [])):
        if not isinstance(section, dict):
            continue
        for position, row in enumerate(section.get("rows", [])):
            if not isinstance(row, dict):
                continue
            cells = row.get("cells")
            if not isinstance(cells, list):
                continue
            expected = 1 if row.get("kind") == "group" else width
            if len(cells) != expected:
                errors.append(
                    "sections[%d].rows[%d]: 有 %d 格，但%s要求 %d 格"
                    % (index, position, len(cells), "group 行" if expected == 1 else "表头", expected)
                )
    return errors


def registry_table_errors(registry, table_files):
    """表登记与 tables/ 下的表文件必须互相说得出话。

    generated 的表由寄存器数据渲染，collected 的表由表文件提供，pending 的表
    两者都没有；任何一个状态对不上，站点上就会出现「说有表却点不开」或
    「有表却没人链」的死链。
    """
    errors = []
    numbers = {table_number_of(path): path for path in table_files}
    known = {}
    for index, table in enumerate(registry.get("tables", [])):
        if not isinstance(table, dict):
            continue
        number = table.get("number")
        known[number] = table.get("status")
        if table.get("status") == "collected" and number not in numbers:
            errors.append(
                "tables[%d]: 表 %r 标为 collected，但 tables/ 下没有 table-%s.json"
                % (index, number, number)
            )
        if table.get("status") == "generated" and number in numbers:
            errors.append(
                "tables[%d]: 表 %r 标为 generated，但它由寄存器数据生成，不应再有表文件"
                % (index, number)
            )
        if table.get("status") == "pending" and number in numbers:
            errors.append(
                "tables[%d]: 表 %r 标为 pending，但 tables/table-%s.json 已经存在"
                % (index, number, number)
            )
    for number, path in sorted(numbers.items()):
        if number not in known:
            errors.append(
                "%s: 表登记里没有表 %r" % (path.name, number)
            )
    return errors


def consistency_errors(document):
    """跨字段约束：这些不该靠 schema 的位置表达，也不该让构建静默吞掉。"""
    errors = []
    errors.extend(table_file_errors(document))
    if document.get("handEdited") and not document.get("handEditNote"):
        errors.append("handEdited 为真时必须写 handEditNote，说明哪些字段是手改的")
    errors.extend(coverage_errors(document))
    errors.extend(checksum_errors(document))
    errors.extend(bit_errors(document))
    return errors


def load_schema(schema_path):
    schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
    return schema, unsupported_keywords(schema)


def validate_data_dir(data_dir, schema_dir):
    """校验数据目录下所有 JSON，返回 (文件数, 错误列表)。"""
    data_path = Path(data_dir)
    errors = []
    files = sorted(data_path.rglob("*.json")) if data_path.is_dir() else []
    if not files:
        return 0, ["%s: 没有找到任何数据文件" % (data_path,)]

    registries = {}
    documents = []
    table_files = {}
    for file_path in files:
        label = file_path.relative_to(data_path.parent).as_posix()
        try:
            document = json.loads(file_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append("%s: JSON 解析失败：%s" % (label, exc))
            continue
        if not isinstance(document, dict):
            errors.append("%s: 顶层必须是对象" % (label,))
            continue
        try:
            schema_path = schema_for(file_path, data_path, schema_dir)
        except ValueError as exc:
            errors.append("%s: %s" % (label, exc))
            continue
        try:
            schema, schema_problems = load_schema(schema_path)
        except OSError as exc:
            errors.append("%s: 无法加载 schema：%s" % (label, exc))
            continue
        for message in schema_problems:
            errors.append("%s: %s" % (label, message))
        schema_errors = validate(document, schema)
        for message in schema_errors:
            errors.append("%s: %s" % (label, message))
        if schema_errors:
            continue
        for message in location_errors(document, file_path, data_path):
            errors.append("%s: %s" % (label, message))
        if is_registry(file_path):
            registries[file_path.parent] = (label, document)
        elif is_table_file(file_path):
            # 表文件比寄存器块多一层 tables/，统一按修订版目录归组。
            table_files.setdefault(file_path.parent.parent, []).append(file_path)
            for message in consistency_errors(document):
                errors.append("%s: %s" % (label, message))
        else:
            documents.append((label, file_path, document))
            for message in consistency_errors(document):
                errors.append("%s: %s" % (label, message))

    for revision_dir, (_label, registry) in sorted(registries.items()):
        blocks = {
            path.stem
            for path in revision_dir.glob("*.json")
            if not is_registry(path)
        }
        for message in registry_errors(registry, blocks):
            errors.append("%s: %s" % (_label, message))
        for message in registry_table_errors(
            registry, table_files.get(revision_dir, [])
        ):
            errors.append("%s: %s" % (_label, message))

    for label, file_path, document in documents:
        registry_entry = registries.get(file_path.parent)
        registry = registry_entry[1] if registry_entry else None
        for message in table_errors(document, registry):
            errors.append("%s: %s" % (label, message))
    return len(files), errors


def main(argv=None):
    parser = argparse.ArgumentParser(description="按 schema/ 校验 data/ 下的结构化 JSON")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="数据目录，默认 data/")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA), help="schema 目录，默认 schema/")
    args = parser.parse_args(argv)

    count, errors = validate_data_dir(args.data, args.schema)
    if errors:
        for message in errors:
            print(message, file=sys.stderr)
        print("校验失败：%d 个数据文件，%d 处问题" % (count, len(errors)), file=sys.stderr)
        return 1
    print("校验通过：%d 个数据文件" % (count,))
    return 0


if __name__ == "__main__":
    sys.exit(main())
