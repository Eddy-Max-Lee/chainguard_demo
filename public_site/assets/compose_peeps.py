import re,os
HERE=os.path.dirname(os.path.abspath(__file__))
# 先把 Open Peeps 的 Flat Assets.zip 解壓到 assets/openpeeps/ 再執行
A=HERE+"/openpeeps/Flat Assets/Separate Atoms/"
OUT=HERE+"/"
INK="#2d3326"
def atom(path):
    s=open(A+path+".svg").read()
    s=s[s.index("</desc>")+7:s.rindex("</svg>")]
    s=re.sub(r'\s*id="[^"]*"','',s)
    s=s.replace('fill="#000000"',f'fill="{INK}"')
    return re.sub(r'\n\s*','',s)
def person(body,head,face,acc=None,x=0,y=0,k=1.0):
    parts=[(f"body/{body}",147,639),(f"head/{head}",372,180),(f"face/{face}",531,366)]
    if acc: parts.append((f"accessories/{acc}",419,421))
    g="".join(f'<g transform="translate({px},{py})">{atom(p)}</g>' for p,px,py in parts)
    return f'<g transform="translate({x},{y}) scale({k})">{g}</g>'
def save(name,vb,inner,label):
    open(OUT+name,"w").write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" role="img" aria-label="{label}"><!-- 人物來自 Open Peeps（Pablo Stanley，CC0） -->{inner}</svg>')
BLOB="#e9eedd"; RED="#b42318"
# 開頭：拿手機、表情擔心的長輩＋驚嘆號對話框
hero=(f'<path fill="{BLOB}" d="M230 560c40-220 260-360 500-330s430 190 450 420-110 450-350 520-520 30-640-130-0-260 40-480z"/>'
 + person("Device","Gray Bun","Concerned","Glasses 4",x=170,y=40,k=0.72)
 + f'<g fill="#fff" stroke="{INK}" stroke-width="8" stroke-linejoin="round"><path d="M860 170h230a40 40 0 0 1 40 40v120a40 40 0 0 1-40 40h-150l-60 56 10-56h-30a40 40 0 0 1-40-40V210a40 40 0 0 1 40-40z"/></g>'
 + f'<path d="M975 215v70M975 320v2" stroke="{RED}" stroke-width="18" stroke-linecap="round"/>'
 + f'<g fill="none" stroke="{INK}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"><circle cx="250" cy="330" r="46" fill="#fff"/><path d="M228 330l16 16 28-32"/><circle cx="330" cy="220" r="32" fill="#fff"/><path d="M319 210a11 11 0 1 1 11 14v8M330 246v1"/></g>')
save("hero.svg","60 60 1140 968",hero,"一位長輩拿著手機，表情擔心，旁邊跳出驚嘆號對話框")
# 三步驟小圖：圓形裁切，只留上半身
steps=[("step-1.svg","Device","Short 2","Calm","Glasses 2","拿著手機準備貼上內容的人"),
       ("step-2.svg","Paper","Long","Suspicious",None,"拿著紙仔細看內容的人"),
       ("step-3.svg","Pointing Up","Short 1","Smile",None,"知道下一步怎麼做的人")]
for fn,b,h,f,a,lab in steps:
    inner=(f'<defs><clipPath id="c"><circle cx="630" cy="620" r="430"/></clipPath></defs>'
      f'<circle cx="630" cy="620" r="430" fill="#fff"/>'
      f'<g clip-path="url(#c)">{person(b,h,f,a,x=0,y=40,k=1)}</g>')
    save(fn,"190 180 880 880",inner,lab)
print("ok")
