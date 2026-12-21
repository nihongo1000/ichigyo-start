"""Install in a dedicated copy AFTER full profiles and nearby-station research."""
from pathlib import Path
import sys

def install(scripts, count):
    if count not in (1,2):
        raise SystemExit('SMALL_COMPARISON_NG count')
    src=Path(__file__).parent
    kit=Path(scripts)
    full=src/'gpt_full_school.py'
    rank=kit/'local_rank.py'
    check=kit/'local_check.py'
    capture=src/'gpt_capture_tables.py'
    if 'forms.append("A")' not in rank.read_text() or 'from gpt_full_school import check' not in (src/'gpt_regional.py').read_text():
        raise SystemExit('Install full profiles first')
    edits=[
      (rank,"['順位', unit]","['番号', unit]"),
      (rank,"[[f'{i}位', linked","[[f'比較{i}', linked"),
      (rank,"print(f'RANK_OK {len(rows)}' if len(rows) >= 3 else f'RANK_FEW {len(rows)}')",
       f"if len(rows) != {count}: raise SystemExit('SMALL_COMPARISON_NG count')\n    print(f'SMALL_COMPARISON_OK {{len(rows)}}')"),
      (check,'if len(used) < 3:',f"if not rank or len(used) != {count} or len(set(used)) != {count} or len(rank['order']) != {count} or set(used) != set(rank['order']):"),
      (check,"^([0-9]{1,2})位","^比較([12])"),
      (check,"if not any(re.search(r'おすすめ', h) and re.search(r'[0-9０-９]+\\s*選', h) for h in h2s):",f"if len(h2s)<2 or '{count}校' not in h2s[1] or '比較' not in h2s[1]:"),
      (capture,r'^(?:第\s*)?([1-9][0-9]*)\s*位',r'^比較([12])'),
      (full,"len(parts)>=3,'教室紹介の位置・数'",f"len(parts)=={count},'教室紹介の位置・数'"),
      (full,"    for hd,(name,section,end) in zip(schools,parts):",
       f"""    need('{count}校' in titles[1] and '比較' in titles[1], '比較見出し')
    need(not re.search(r'ランキング|[0-9０-９]+位|[0-9０-９]+選',plain(body)), '少数比較に順位は不可')
    need('番号' in plain(table[0]) and all('比較'+str(i) in plain(table[0]) for i in range(1,{count+1})), '比較表の番号')
    for i,(hd,(name,section,end)) in enumerate(zip(schools,parts),1):
        need(name.startswith(f'比較{{i}}：'),'比較順')""")]
    output={}
    for path,old,new in edits:
        data=output.get(path,path.read_text())
        if new in data:continue
        if data.count(old)!=1:raise SystemExit('SMALL_COMPARISON_NG '+path.name+' '+old)
        output[path]=data.replace(old,new)
    for path,data in output.items():compile(data,str(path),'exec')
    for path,data in output.items():path.write_text(data)
    print('SMALL_COMPARISON_INSTALLED',count)

if __name__=='__main__':install(sys.argv[1],int(sys.argv[2]))
