"""Descriptive contrasts on complete triads only. Primary pairwise tests remain separate."""
import pandas as pd
from scipy.stats import t
import plot_style as ps
b=pd.read_csv(ps.DATA/'bridge_per_trial.csv')
assert b.state_status.eq('VALID').all()
w=b.pivot(index=['cond_id','block'],columns='arm',values='lpips_mean')
labels={'OD_50_NAT':'Outdoor 50','OD_50_RTT40':'Outdoor 50, RTT 40 ms','BO_10_NAT':'Bonsai 10','BO_50_NAT':'Bonsai 50'}
rows=[]
for k,name in labels.items():
    z=w.loc[k].dropna()
    n=len(z)
    assert n==(5 if 'RTT' in k else 6)
    cells=[]
    for a,c in [('N','L'),('L','FCD'),('N','FCD')]:
        d=z[a]-z[c]
        hw=t.ppf(.975,n-1)*d.sem()
        cell='%.1f$\\pm$%.1f'%(d.mean()*1000,1000*hw)
        # revision 25: shade only the L-to-F increment column, including the small Bonsai 50 value
        cells.append(('\\cellcolor{gainblue}' if (a,c)==('L','FCD') else '')+cell)
    rows.append(' & '.join([name,str(n),*cells])+r' \\')
(ps.ROOT/'paper'/'generated'/'tab_bridge.tex').write_text('\n'.join([r'\begin{tabular}{@{}lrrrr@{}}',r'\toprule',r'Scene, Mb/s & Blocks & P to L & L to C & P to C \\',r'\midrule',*rows,r'\bottomrule',r'\end{tabular}'])+'\n')
