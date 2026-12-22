import { useQuery } from '@tanstack/react-query'
import { ClipboardList, FlaskConical } from 'lucide-react'
import { get } from '../lib/api'
import { Badge, EmptyState, ErrorState, Loading, PageTitle, Panel } from '../components/Primitives'

type Props={title:string;eyebrow:string;description:string;endpoint:string;columns:string[];note?:string}
export default function ResourcePage({title,eyebrow,description,endpoint,columns,note}:Props){
 const query=useQuery({queryKey:['resource',endpoint],queryFn:()=>get<Record<string,unknown>[]>(endpoint)})
 return <div><PageTitle eyebrow={eyebrow} title={title} description={description}/>{note&&<div className="mb-4 rounded-xl border border-blue-100 bg-blue-50 p-3 text-xs leading-5 text-blue-700 dark:border-blue-900/30 dark:bg-blue-950/20 dark:text-blue-200">{note}</div>}
  <Panel><div className="flex items-center justify-between border-b border-slate-100 px-5 py-4 dark:border-slate-800"><div className="flex items-center gap-3"><div className="grid h-9 w-9 place-items-center rounded-xl bg-blue-50 text-blue-600 dark:bg-blue-950/40"><ClipboardList size={17}/></div><div><h2 className="text-sm font-extrabold">{title} records</h2><p className="text-[10px] text-slate-400">Read access follows your clinic role permissions.</p></div></div><Badge tone="blue">{query.data?.length??0} records</Badge></div>
   {query.isLoading?<Loading/>:query.error?<div className="p-4"><ErrorState message={(query.error as Error).message} retry={()=>query.refetch()}/></div>:query.data?.length?<div className="table-wrap"><table><thead><tr>{columns.map(c=><th key={c}>{c.replaceAll('_',' ')}</th>)}</tr></thead><tbody>{query.data.map((row,i)=><tr key={String(row.id??i)}>{columns.map(c=><td key={c}>{renderValue(row[c])}</td>)}</tr>)}</tbody></table></div>:<EmptyState title="No records to show" body="Records created by the clinical workflow will appear here."/>}
  </Panel>
 </div>
}
function renderValue(value:unknown){if(value===null||value===undefined||value==='')return <span className="text-slate-300">—</span>;if(typeof value==='boolean')return <Badge tone={value?'green':'slate'}>{value?'Yes':'No'}</Badge>;if(typeof value==='object')return <span className="text-[10px] text-slate-400">{JSON.stringify(value).slice(0,70)}</span>;const text=String(value);return <span className="text-xs">{text.length>52?text.slice(0,52)+'…':text}</span>}
