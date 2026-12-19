import re,glob,collections,sys
for f in sorted(glob.glob(sys.argv[1]+"/*.md")):
    body=open(f).read().split("\n",2)[2]
    sec="(top)"; out=[]
    for m in re.finditer(r"^(## [^\n]*|\*\*(?:Fill in|Example):\*\*)[ \t]*$|```[^\n]*\n(.*?)```", body, re.M|re.S):
        if m.group(1): sec=m.group(1)
        else: out.append((m.group(2).strip(),sec))
    c=collections.defaultdict(list)
    for code,sec in out: c[code].append(sec)
    d={k:v for k,v in c.items() if len(v)>1}
    if d:
        print(f[-6:-3]); [print("   ",v,"::",k[:80].replace("\n"," / ")) for k,v in d.items()]
