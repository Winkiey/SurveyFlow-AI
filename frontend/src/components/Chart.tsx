import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
export default function Chart({option,height=300,title}:{option:any;height?:number;title?:string}){
  const ref=useRef<HTMLDivElement>(null);
  useEffect(()=>{ if(!ref.current)return; const chart=echarts.init(ref.current); chart.setOption(option); const onResize=()=>chart.resize(); window.addEventListener('resize',onResize); return ()=>{window.removeEventListener('resize',onResize);chart.dispose();}; },[JSON.stringify(option)]);
  return(<div>{title&&<h3 className="font-semibold mb-2">{title}</h3>}<div ref={ref} style={{height,width:'100%'}} role="img" aria-label={title||'chart'}/></div>);
}
