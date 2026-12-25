"""DNA sequence analytics for non-clinical research and education."""
from __future__ import annotations
_VALID=set("ACGTN");_COMPLEMENT=str.maketrans("ACGTN","TGCAN")
_CODONS=dict(zip("TTT TTC TTA TTG TCT TCC TCA TCG TAT TAC TAA TAG TGT TGC TGA TGG CTT CTC CTA CTG CCT CCC CCA CCG CAT CAC CAA CAG CGT CGC CGA CGG ATT ATC ATA ATG ACT ACC ACA ACG AAT AAC AAA AAG AGT AGC AGA AGG GTT GTC GTA GTG GCT GCC GCA GCG GAT GAC GAA GAG GGT GGC GGA GGG".split(),"FFLLSSSSYY**CC*WLLLLLLLPPPPHHQQRRRRIIIMTTTTNNKKSSRRVVVVAAAADDEEGGGG"))
def normalize_dna(sequence:str)->str:
 s="".join(sequence.split()).upper()
 if not s or len(s)>100000:raise ValueError("DNA sequence must contain 1..100000 bases")
 bad=sorted(set(s)-_VALID)
 if bad:raise ValueError(f"Invalid DNA symbols: {''.join(bad)}")
 return s
def analyze_dna_sequence(sequence:str)->dict[str,object]:
 s=normalize_dna(sequence);known=len(s)-s.count("N");gc=s.count("G")+s.count("C")
 return {"length":len(s),"counts":{b:s.count(b) for b in "ACGTN"},"gc_content_percent":round(100*gc/known,4) if known else None,"ambiguous_bases":s.count("N"),"reverse_complement":s.translate(_COMPLEMENT)[::-1],"scope":"Sequence statistics only; not medical or clinical advice."}
def count_kmers(sequence:str,k:int=3)->dict[str,int]:
 s=normalize_dna(sequence)
 if type(k)is not int or not 1<=k<=12 or k>len(s):raise ValueError("k must be 1..12 and <= sequence length")
 d={}
 for i in range(len(s)-k+1):
  w=s[i:i+k]
  if "N" not in w:d[w]=d.get(w,0)+1
 return dict(sorted(d.items()))
def gc_windows(sequence:str,window_size:int,step:int=1)->list[dict[str,float|int]]:
 s=normalize_dna(sequence)
 if type(window_size)is not int or not 1<=window_size<=len(s) or type(step)is not int or step<1:raise ValueError("invalid window_size/step")
 out=[]
 for i in range(0,len(s)-window_size+1,step):
  w=s[i:i+window_size];known=len(w)-w.count("N");out.append({"start":i,"end":i+window_size,"gc_percent":100*(w.count("G")+w.count("C"))/known if known else 0.})
 return out
def translate_coding_frame(sequence:str,frame:int=0)->str:
 s=normalize_dna(sequence)
 if type(frame)is not int or frame not in (0,1,2):raise ValueError("frame must be 0, 1, or 2")
 return "".join(_CODONS.get(s[i:i+3],"X") for i in range(frame,len(s)-2,3))
