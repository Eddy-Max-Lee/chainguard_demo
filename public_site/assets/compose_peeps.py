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

# ── 心靈樹洞：靠著樹、抱著膝蓋坐著的人（Open Peeps 坐姿）＋自繪的樹 ──
def sitting(pose, head, face, acc=None):
    parts = [(f"pose/sitting/{pose}", -81, 637), (f"head/{head}", 345, 180), (f"face/{face}", 345 + 159, 180 + 186)]
    if acc:
        parts.append((f"accessories/{acc}", 345 + 47, 180 + 241))
    return "".join(f'<g transform="translate({x},{y})">{atom(p)}</g>' for p, x, y in parts)

def tree():
    # 直接畫在 Open Peeps 的座標裡：樹幹在人的背後，地面 y=2186
    return (
        f'<g fill="none" stroke="{INK}" stroke-width="10" stroke-linecap="round" stroke-linejoin="round">'
        '<path fill="#d6e0c4" d="M-900 200c-200-300 0-700 400-700 100-300 600-400 800-100 300-100 600 200 500 500 200 200 0 560-300 500-200 200-600 200-800 0-300 100-600-100-600-200z"/>'
        '<path d="M-560-260c60 90 190 120 290 60M260-330c60 80 160 90 240 40M-760 160c70 60 170 70 250 20M460 180c60 60 150 60 210 10" stroke="#7d8f68"/>'
        '<path fill="#fff" d="M-460 2186c60-300 100-900 80-1500-120-120-240-260-300-420 140 120 260 200 380 220 20-140 40-240 100-340 20 140 30 240 80 320 120-40 240-140 340-280-60 200-180 340-320 420-20 600 40 1200 140 1580z"/>'
        f'<ellipse cx="-215" cy="1250" rx="80" ry="120" fill="{INK}"/>'
        '<path d="M-330 1700c30 30 40 80 30 130M-150 800c-20 40-20 90 0 130" stroke="#7d8f68"/>'
        '</g>'
        '<path fill="#ffe27a" d="M-215 1300c-50-26-76-58-76-84a38 38 0 0 1 76-8 38 38 0 0 1 76 8c0 26-26 58-76 84z"/>')

def build_tree_hollow(px=-90, py=0, vb="-1250 -880 2850 3130"):
    person = f'<g transform="translate({px},{py})">{sitting("closed_legs-1", "Medium Straight", "Calm")}</g>'
    ground = f'<path d="M-1100 2186H1650" stroke="{INK}" stroke-width="10" stroke-linecap="round"/>'
    bubble = (f'<g transform="translate(1000,-20)"><path d="M40 0h300a40 40 0 0 1 40 40v120a40 40 0 0 1-40 40H170l-70 60 12-60H40a40 40 0 0 1-40-40V40A40 40 0 0 1 40 0z" fill="#fff" stroke="{INK}" stroke-width="10" stroke-linejoin="round"/>'
              f'<g fill="{INK}"><circle cx="110" cy="100" r="18"/><circle cx="190" cy="100" r="18"/><circle cx="270" cy="100" r="18"/></g></g>')
    inner = tree() + ground + person + bubble
    open(OUT + "tree-hollow.svg", "w").write(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" role="img" aria-label="一個人靠著樹、抱著膝蓋坐著，旁邊有一個對話泡泡">'
        '<!-- 人物來自 Open Peeps（Pablo Stanley，CC0）；樹與對話泡泡是 ChainGuard 自繪 -->' + inner + '</svg>')

if __name__ == "__main__":
    import sys
    if "tree" in sys.argv:
        build_tree_hollow()
