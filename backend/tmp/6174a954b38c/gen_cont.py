import json

with open("dvp_classification_output.json", encoding="utf-8") as f:
    data = json.load(f)

idx = next(i for i, x in enumerate(data) if x["seq"] == "128")
rest = data[idx + 1:]
chunks = [rest[i : i + 40] for i in range(0, len(rest), 40)]

for i, chunk in enumerate(chunks):
    s = json.dumps(chunk, ensure_ascii=False, separators=(",", ":"))
    s = s[1:-1]  # strip outer []
    if i == 0:
        prefix = ':false,"manual_reason":"","confidence":"high","reasoning":"当[是否进行检查]为<是>时，[临床意义]不能为空"},'
        s = prefix + s
    else:
        s = "," + s
    if i == len(chunks) - 1:
        s += "]"
    with open(f"cont{i + 1}.txt", "w", encoding="utf-8") as out:
        out.write(s)
    print(f"cont{i + 1}: {len(chunk)} items, {len(s)} chars")
