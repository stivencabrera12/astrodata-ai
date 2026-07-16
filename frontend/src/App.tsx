import {DragEvent,useMemo,useRef,useState} from 'react'
import {useMutation,useQuery,useQueryClient} from '@tanstack/react-query'
import Plot from './Plot'
import {
  ArrowLeft,ArrowRight,BookOpen,Check,ChevronDown,CircleDot,Download,FileSearch,
  FileUp,FlaskConical,Gauge,Menu,Orbit,Play,Radio,ShieldCheck,Sparkles,
  Settings,Telescope,TriangleAlert,X
} from 'lucide-react'
import * as api from './api'
import FitsLab from './FitsLab'
import HelpCenter from './HelpCenter'
import type {AIStatus,AnalysisOptions,AnalysisResult,Insight} from './types'

const format=(value:number)=>Math.abs(value)>=1000?value.toExponential(2):value.toLocaleString('es',{maximumFractionDigits:5})
const scientific=(value:number|null)=>value===null?'—':value!==0&&Math.abs(value)<.001?value.toExponential(2).replace('e',' × 10^'):format(value)

function downloadScientificReport(result:AnalysisResult){
  const d=result.diagnostics
  const value=(item:number|null)=>item===null?'No disponible':String(item)
  const report=`# AstroData — informe científico reproducible

## Identificación y procedencia
- Archivo: ${result.filename}
- SHA-256: ${result.sha256}
- Tamaño: ${result.size_bytes} bytes
- Pipeline: AstroData Scientific Core v2.2
- Puntos válidos: ${result.stats.valid}/${result.stats.count}
- Columnas: ${result.columns.join(', ')}

## Métodos
- Anomalías: ${d.anomaly_method}, umbral ${d.anomaly_threshold} sigma
- Periodicidad general: Lomb–Scargle
- Búsqueda de tránsitos: Box Least Squares
- Incertidumbres: ${d.uncertainty_source}
- Método seleccionado: ${d.period_method}

## Candidato temporal
- Disposición automática: ${d.candidate_disposition}
- Período seleccionado: ${value(result.period_candidate)}
- Período Lomb–Scargle: ${value(d.lomb_scargle_period)}
- Período BLS: ${value(d.bls_period)}
- Época central: ${value(d.transit_epoch)}
- Duración: ${value(d.transit_duration)}
- Profundidad: ${d.transit_depth===null?'No disponible':`${d.transit_depth} (${d.transit_depth*100} %)`}
- Error de profundidad: ${value(d.transit_depth_error)}
- S/N del tránsito: ${value(d.transit_signal_to_noise)}
- SDE BLS: ${value(d.bls_signal_detection_efficiency)}
- Eventos observados: ${d.observed_transits}
- Puntos en tránsito: ${d.in_transit_points}
- Ciclo de trabajo: ${value(d.transit_duty_cycle)}
- RMS residual: ${value(d.residual_rms)}

## Controles contra falsos positivos
- Diferencia par/impar: ${value(d.odd_even_difference_sigma)} sigma
- Eclipse secundario: ${value(d.secondary_eclipse_snr)} sigma
- Armónico: ${d.harmonic_warning??'No identificado'}
- Banderas pendientes: ${d.vetting_flags.join(', ')||'Ninguna'}

## Limitaciones obligatorias
Este resultado identifica una señal compatible con tránsito; no confirma un planeta. La clasificación requiere calibración instrumental, detrending alternativo, prueba de centroides con imágenes, contaminación de fuentes vecinas, contraste con catálogos y observaciones independientes.
`
  const url=URL.createObjectURL(new Blob([report],{type:'text/markdown;charset=utf-8'}));const link=document.createElement('a');link.href=url;link.download=`${result.filename.replace(/\.[^.]+$/,'')}_informe_cientifico.md`;link.click();URL.revokeObjectURL(url)
}

function Brand(){return <div className="brand"><div className="brandMark"><Orbit/></div><div><b>ASTRODATA</b><span>MISSION AI</span></div></div>}

function Header({advanced,setAdvanced,aiConfigured,onAISettings,onHelp}:{advanced:boolean;setAdvanced:(value:boolean)=>void;aiConfigured:boolean;onAISettings:()=>void;onHelp:()=>void}){
  return <header className="header">
    <Brand/>
    <nav><a href="#mission">MISIÓN</a><a href="#method">MÉTODO</a><a href="#assistant">COPILOTO</a><button onClick={onHelp}>MANUAL</button></nav>
    <div className="headerRight"><div className="online"><i/> SISTEMA ACTIVO</div><button className={aiConfigured?'aiStatusButton ready':'aiStatusButton'} onClick={onAISettings}><Sparkles/> {aiConfigured?'IA LISTA':'CONFIGURAR IA'}</button><button className="modeSwitch" onClick={()=>setAdvanced(!advanced)}><span>{advanced?'CIENTÍFICO':'SIMPLE'}</span><i className={advanced?'on':''}/></button><button className="menu" aria-label="Abrir menú"><Menu/></button></div>
  </header>
}

function MissionSteps({active}:{active:number}){
  const steps=[['01','ELIGE'],['02','ANALIZA'],['03','ENTIENDE']]
  return <div className="missionSteps">{steps.map(([number,label],index)=><div className={index+1<=active?'step active':'step'} key={number}><span>{index+1<active?<Check/>:number}</span><b>{label}</b><i/></div>)}</div>
}

function Landing({onUpload,onDemo,onDrop,onFitsLab,advanced,options,setOptions}:{onUpload:()=>void;onDemo:()=>void;onDrop:(file:File)=>void;onFitsLab:()=>void;advanced:boolean;options:AnalysisOptions;setOptions:(options:AnalysisOptions)=>void}){
  const [dragging,setDragging]=useState(false)
  const drop=(event:DragEvent)=>{event.preventDefault();setDragging(false);const file=event.dataTransfer.files[0];if(file)onDrop(file)}
  return <main id="mission" className="landing">
    <section className="hero">
      <div className="heroCopy"><p className="kicker"><Radio/> PLATAFORMA DE INTELIGENCIA ASTRONÓMICA</p><h1>EL CIELO HABLA<br/>EN <em>DATOS.</em></h1><p className="heroText">Convierte observaciones complejas en evidencia clara. Nuestro motor científico encuentra patrones; tú decides qué significan.</p><div className="heroActions"><button className="launch" onClick={onDemo}><Play/> INICIAR MISIÓN DEMO <ArrowRight/></button><button className="textButton" onClick={onUpload}><FileUp/> USAR MIS DATOS</button></div></div>
      <div className="planet" aria-hidden="true"><img src="/assets/exoplanet-hero.png" alt=""/><div className="cloudLayer cloudOne"/><div className="cloudLayer cloudTwo"/><div className="planetGrid"/><div className="planetCore"/><div className="orbitLine one"><i/></div><div className="orbitLine two"><i/></div><div className="coordinates">RA 12h 31m 14s<br/>DEC −11° 09′ 41″</div><div className="telemetry"><span>SEÑAL</span><b>98.4%</b><i/></div></div>
    </section>
    <MissionSteps active={1}/>
    <section className="startPanel">
      <div className="startIntro"><span>01 / PREPARAR</span><h2>Elige cómo comenzar</h2><p>No necesitas saber astronomía. Te explicaremos cada resultado y siempre mostraremos cómo se calculó.</p></div>
      <div className="startOptions">
        <button className="missionCard featured" onClick={onDemo}><div className="cardIcon"><Sparkles/></div><div><small>RECOMENDADO · 10 SEGUNDOS</small><h3>Explorar una misión guiada</h3><p>Usa una curva de luz preparada y descubre dos eventos candidatos.</p></div><ArrowRight/></button>
        <button className={dragging?'missionCard upload dragging':'missionCard upload'} onClick={onUpload} onDragOver={e=>{e.preventDefault();setDragging(true)}} onDragLeave={()=>setDragging(false)} onDrop={drop}><div className="cardIcon"><FileUp/></div><div><small>CSV · JSON · FITS · DAT</small><h3>Analizar mis observaciones</h3><p>Arrastra un archivo aquí o selecciónalo. Máximo 25 MB.</p></div><ArrowRight/></button>
        <button className="missionCard professional" onClick={onFitsLab}><div className="cardIcon"><Telescope/></div><div><small>PIPELINE 2.0 · ES / EN</small><h3>Laboratorio FITS profesional</h3><p>Bias, dark, flat, WCS, fotometría, BJD-TDB, Gaia y validación entre noches.</p></div><ArrowRight/></button>
      </div>{advanced&&<div className="advancedSetup"><div><Settings/><span><b>CONFIGURACIÓN CIENTÍFICA</b><small>Estos parámetros cambian realmente el cálculo del backend.</small></span></div><label>Método de anomalías<select value={options.anomalyMethod} onChange={event=>setOptions({...options,anomalyMethod:event.target.value as AnalysisOptions['anomalyMethod']})}><option value="robust_zscore">Z-score robusto · recomendado</option><option value="zscore">Z-score clásico</option><option value="iqr">Rango intercuartílico</option><option value="isolation_forest">Isolation Forest</option></select></label><label>Umbral: {options.threshold.toFixed(1)}<input type="range" min="1" max="6" step="0.5" value={options.threshold} onChange={event=>setOptions({...options,threshold:Number(event.target.value)})}/><small>Menor = más sensible · Mayor = menos falsos positivos</small></label></div>}
    </section>
    <section className="promise"><div><ShieldCheck/><b>TUS DATOS NO SALEN DEL LABORATORIO</b><p>El archivo se procesa localmente. La IA solo recibe resultados resumidos.</p></div><div><FlaskConical/><b>CIENCIA ANTES QUE IA</b><p>Las métricas las calculan Astropy y NumPy, no un modelo de lenguaje.</p></div><div><BookOpen/><b>APRENDE MIENTRAS EXPLORAS</b><p>Cada término técnico incluye una explicación comprensible.</p></div></section>
  </main>
}

function Loading({progress,isDemo}:{progress:number;isDemo:boolean}){
  const stage=progress>75?'Preparando visualización':progress>40?'Buscando patrones':'Validando observación'
  return <main className="loadingMission"><MissionSteps active={2}/><div className="engine"><div className="engineRings"><Orbit/><i/><i/></div><p className="kicker">MOTOR CIENTÍFICO EN EJECUCIÓN</p><h1>{stage}</h1><p>{isDemo?'Cargando la misión guiada…':'Procesando tus datos sin alterar el archivo original…'}</p><div className="engineProgress"><i style={{width:`${isDemo?78:Math.max(progress,12)}%`}}/></div><div className="engineTasks"><span className="done"><Check/> Formato verificado</span><span className={progress>35||isDemo?'done':''}><Check/> Valores normalizados</span><span className={progress>70||isDemo?'done':''}><Check/> Candidatos calculados</span></div></div></main>
}

function Finding({number,title,text,tone='neutral'}:{number:string;title:string;text:string;tone?:string}){
  return <article className={`finding ${tone}`}><span>{number}</span><div><h3>{title}</h3><p>{text}</p></div></article>
}

function SimpleExplanation({result}:{result:AnalysisResult}){
  const quality=result.quality_score>=85?'Los datos están en muy buen estado':result.quality_score>=65?'Los datos son utilizables con precaución':'Los datos necesitan revisión'
  return <section className="understand"><div className="sectionTitle"><span>01</span><div><p className="kicker">QUÉ ENCONTRAMOS</p><h2>La historia detrás de la señal</h2></div></div><div className="findings">
    <Finding number={`${result.quality_score}%`} title={quality} text={`${result.stats.valid} de ${result.stats.count} mediciones pudieron analizarse correctamente.`} tone="good"/>
    <Finding number={String(result.anomalies.length)} title={result.anomalies.length===1?'Cambio fuera de lo normal':'Cambios fuera de lo normal'} text={result.anomalies.length?'Son puntos que se alejan mucho del comportamiento habitual. Son candidatos, no descubrimientos.':'No encontramos puntos que superen el umbral de alerta.'} tone={result.anomalies.length?'alert':'good'}/>
    <Finding number={result.period_candidate?format(result.period_candidate):'—'} title="Ritmo posible de repetición" text={result.period_candidate?`La señal parece repetir parte de su comportamiento cada ${format(result.period_candidate)} unidades de tiempo. Debe confirmarse con más observaciones.`:'No hay suficiente evidencia para proponer un ritmo repetitivo.'}/>
  </div></section>
}

function ScientificDetails({result}:{result:AnalysisResult}){
  const labels:Record<string,string>={alternate_detrending_not_tested:'falta repetir con detrending alternativo',centroid_test_requires_image_data:'la prueba de centroides requiere imágenes',low_transit_snr:'S/N de tránsito bajo',fewer_than_three_events:'menos de tres eventos',odd_even_depth_mismatch:'profundidades par/impar incompatibles',significant_secondary_eclipse:'eclipse secundario significativo',implausibly_long_event:'duración relativa demasiado larga',deep_eclipse_like_event:'evento demasiado profundo'}
  const disposition:Record<string,string>={transit_like_candidate:'candidato con forma de tránsito',likely_astrophysical_false_positive:'posible falso positivo astrofísico',needs_follow_up:'necesita seguimiento',insufficient_evidence:'evidencia insuficiente'}
  const original=result.diagnostics
  const d={...original,period_candidate:result.period_candidate,method_notes:[...original.method_notes,`Clasificación automática: ${disposition[original.candidate_disposition]??original.candidate_disposition}.`,`Controles todavía pendientes: ${original.vetting_flags.map(flag=>labels[flag]??flag).join('; ')||'ninguno'}.`]}
  const transit=d.period_method==='box_least_squares'
  const metrics=[['S/N DEL TRÁNSITO',d.transit_signal_to_noise===null?'—':format(d.transit_signal_to_noise),'Significancia de la caída, no del promedio'],['PROFUNDIDAD',d.transit_depth===null?'—':`${format(d.transit_depth*100)}%`,'Fracción de luz bloqueada'],['DURACIÓN',d.transit_duration===null?'—':format(d.transit_duration),'En las unidades del eje temporal'],['EVENTOS',String(d.observed_transits),'Tránsitos independientes observados'],['PAR / IMPAR',d.odd_even_difference_sigma===null?'—':`${format(d.odd_even_difference_sigma)}σ`,'Menor de 3σ favorece coherencia'],['SECUNDARIO',d.secondary_eclipse_snr===null?'—':`${format(d.secondary_eclipse_snr)}σ`,'Menor de 5σ supera el control'],['CADENCIA',d.sampling_cadence===null?'—':format(d.sampling_cadence),'Separación típica entre muestras'],['FAP LOMB–SCARGLE',scientific(d.false_alarm_probability),'Corresponde al período sinusoidal LS']]
  return <section id="method" className="scientific"><div className="sectionTitle"><span>02</span><div><p className="kicker">MODO CIENTÍFICO</p><h2>Diagnóstico avanzado, explicado</h2></div><div className="methodTag">{d.anomaly_method.toUpperCase()} · {d.anomaly_threshold}σ · LS + BLS</div></div><div className={d.period_reliable?'periodVerdict reliable':'periodVerdict'}><CircleDot/><div><b>{d.period_reliable?'El candidato supera los controles automáticos':'El candidato todavía es preliminar'}</b><p>{transit?(d.period_reliable?'BLS: S/N suficiente, tres eventos, consistencia par/impar y sin eclipse secundario fuerte.':'La forma de tránsito no supera todos los controles de fiabilidad.'):'Lomb–Scargle detecta repetición general; todavía no hay una firma de tránsito robusta.'}</p></div><span>{d.period_candidate===undefined?'SIN PERÍODO':`${d.period_method==='box_least_squares'?'BLS':'LS'} · ${format(result.period_candidate??0)}`}</span></div>{d.harmonic_warning&&<div className="harmonicNotice"><Orbit/><div><b>ARMÓNICO RESUELTO AUTOMÁTICAMENTE</b><p>{d.harmonic_warning}</p></div></div>}<div className="periodCompare"><article><small>LOMB–SCARGLE · SEÑAL GENERAL</small><b>{d.lomb_scargle_period===null?'—':format(d.lomb_scargle_period)}</b><p>Busca oscilaciones; puede priorizar múltiplos o fracciones.</p></article><article className={transit?'selected':''}><small>BOX LEAST SQUARES · TRÁNSITO</small><b>{d.bls_period===null?'—':format(d.bls_period)}</b><p>Modela período, profundidad, duración y época central.</p></article><article><small>MÉTODO SELECCIONADO</small><b>{transit?'BLS':'LOMB–SCARGLE'}</b><p>La selección depende de la forma y los controles físicos.</p></article></div><div className="metricGrid transitMetrics">{metrics.map(([label,value,help])=><article key={label}><small>{label}</small><b>{value}</b><p>{help}</p></article>)}</div>{d.phase.length>0&&<div className="phasePanel"><header><div><small>CURVA PLEGADA POR FASE</small><h3>Todos los eventos alineados en un ciclo</h3></div><span>ÉPOCA {d.transit_epoch===null?'—':format(d.transit_epoch)}</span></header><Plot data={[{x:d.phase,y:d.phase_flux,type:'scatter',mode:'markers',marker:{size:6,color:'#dce4e9',opacity:.65},name:'Mediciones',hovertemplate:'fase %{x:.4f}<br>flujo %{y:.6f}<extra></extra>'},{x:d.phase,y:d.phase_model,type:'scatter',mode:'lines',line:{color:'#ff6546',width:3},name:'Modelo BLS',hoverinfo:'skip'}]} layout={{autosize:true,height:360,paper_bgcolor:'transparent',plot_bgcolor:'transparent',font:{color:'#7f8992',family:'Manrope'},margin:{l:65,r:25,t:20,b:55},xaxis:{title:{text:'FASE ORBITAL'},gridcolor:'#20262c'},yaxis:{title:{text:'FLUJO NORMALIZADO'},gridcolor:'#20262c'},legend:{orientation:'h',x:0,y:1.1}}} config={{responsive:true,displaylogo:false}} useResizeHandler style={{width:'100%'}}/></div>}<div className="methodNotes">{d.method_notes.map((note,index)=><p key={note}><span>{index+1}</span>{note}</p>)}</div><div className="audit"><ShieldCheck/><div><b>Archivo verificable</b><p>SHA-256: <code>{result.sha256}</code></p></div><div><b>Pipeline</b><p>AstroData Scientific Core v2.1</p></div><div><b>Columnas</b><p>{result.columns.join(' · ')}</p></div></div></section>
}

function InsightCard({data}:{data:Insight}){
  return <div className="insight"><div className="insightTop"><span><Sparkles/> {data.source}</span><b>{Math.round(data.confidence*100)}% confianza contextual</b></div><h3>{data.title}</h3><p>{data.summary}</p><div className="insightColumns"><div><b>EVIDENCIA UTILIZADA</b>{data.evidence.map(item=><p key={item}><Check/> {item}</p>)}</div><div><b>SIGUIENTE ACCIÓN</b>{data.recommended_actions.slice(0,3).map(item=><p key={item}><ArrowRight/> {item}</p>)}</div></div><small>{data.disclaimer}</small></div>
}

function Copilot({result}:{result:AnalysisResult}){
  const questions=['Explícame lo importante','¿Qué debo verificar ahora?','¿La señal parece repetirse?']
  const [question,setQuestion]=useState(questions[0]);const [level,setLevel]=useState('beginner')
  const ai=useMutation({mutationFn:()=>api.insight(result.id,question,level)})
  return <section id="assistant" className="copilot"><div className="sectionTitle inverse"><span>03</span><div><p className="kicker">COPILOTO DE MISIÓN</p><h2>Pregunta sin saber términos técnicos</h2></div></div><div className="copilotBody"><div className="questionBox"><label>QUIERO ENTENDER</label><div className="suggestions">{questions.map(item=><button key={item} className={question===item?'selected':''} onClick={()=>setQuestion(item)}>{item}</button>)}</div><textarea value={question} onChange={e=>setQuestion(e.target.value)} rows={3}/><div className="askRow"><label>Nivel<select value={level} onChange={e=>setLevel(e.target.value)}><option value="beginner">Sin conocimientos previos</option><option value="student">Estudiante</option><option value="technical">Técnico</option><option value="researcher">Investigador</option></select><ChevronDown/></label><button onClick={()=>ai.mutate()} disabled={ai.isPending||question.length<3}>{ai.isPending?'INTERPRETANDO…':'OBTENER EXPLICACIÓN'} <ArrowRight/></button></div><p className="privacy"><ShieldCheck/> El copiloto recibe métricas resumidas, nunca tu archivo.</p></div><div className="answerBox">{ai.data?<InsightCard data={ai.data}/>:ai.error?<div className="answerEmpty error"><TriangleAlert/><h3>Copiloto temporalmente inactivo</h3><p>El análisis científico sigue disponible y no se perdió ningún dato.</p></div>:<div className="answerEmpty"><Sparkles/><h3>Tu copiloto está listo</h3><p>Elige una pregunta o escribe la tuya. La respuesta distinguirá hechos, interpretación y limitaciones.</p></div>}</div></div></section>
}

function AISettings({status,onClose}:{status:AIStatus;onClose:()=>void}){
  const queryClient=useQueryClient();const [apiKey,setApiKey]=useState('');const [model,setModel]=useState(status.model||'gpt-5.6')
  const save=useMutation({mutationFn:()=>api.configureAI(apiKey,model),onSuccess:data=>{setApiKey('');queryClient.setQueryData(['ai-status'],data)}})
  const clear=useMutation({mutationFn:api.clearAI,onSuccess:data=>queryClient.setQueryData(['ai-status'],data)})
  const test=useMutation({mutationFn:api.testAI})
  return <div className="modalBackdrop" onMouseDown={event=>{if(event.target===event.currentTarget)onClose()}}><section className="aiModal"><header><div><p className="kicker"><Sparkles/> CONFIGURACIÓN DEL COPILOTO</p><h2>Inteligencia artificial</h2></div><button onClick={onClose}><X/></button></header><div className={status.configured?'aiConnection connected':'aiConnection'}><i/><div><b>{status.configured?'OpenAI está configurado':'Motor local activo'}</b><p>{status.message}</p></div><span>{status.configured?'CONECTADO':'SIN CLAVE'}</span></div><div className="aiFlow"><div><span>1</span><b>El motor científico calcula</b><p>Astropy, NumPy y Scikit-learn producen métricas reales.</p></div><ArrowRight/><div><span>2</span><b>Se crea un resumen seguro</b><p>No enviamos el archivo, ni las series completas.</p></div><ArrowRight/><div><span>3</span><b>OpenAI explica</b><p>La salida estructurada se valida con Pydantic.</p></div></div><div className="configForm"><label>Modelo autorizado<input value={model} onChange={event=>setModel(event.target.value)} placeholder="gpt-5.6"/></label><label>Clave de API<input type="password" value={apiKey} onChange={event=>setApiKey(event.target.value)} placeholder={status.configured?'••••••••••••••••••••':'Pega tu clave aquí'}/><small>Se guarda solo en la memoria del backend y desaparece al reiniciarlo.</small></label><button className="saveAI" disabled={apiKey.length<20||save.isPending} onClick={()=>save.mutate()}>{save.isPending?'GUARDANDO…':'ACTIVAR EN ESTA SESIÓN'} <ArrowRight/></button></div>{(save.error||test.error)&&<p className="configError">No se pudo completar. Verifica la clave, el modelo y que tu proyecto de OpenAI tenga acceso.</p>}{test.data&&<p className="configSuccess"><Check/> Conexión comprobada con {test.data.model}: {test.data.message}</p>}<footer><div><b>Modelo actual</b><span>{status.model}</span></div><div><b>Origen de clave</b><span>{status.key_origin}</span></div>{status.configured&&<><button onClick={()=>test.mutate()} disabled={test.isPending}>{test.isPending?'PROBANDO…':'PROBAR CONEXIÓN'}</button><button className="danger" onClick={()=>clear.mutate()}>ELIMINAR CLAVE</button></>}</footer></section></div>
}

function Results({result,advanced,onReset}:{result:AnalysisResult;advanced:boolean;onReset:()=>void}){
  const anomalyX=useMemo(()=>result.anomalies.map(item=>result.x[item.index]).filter(value=>value!==undefined),[result])
  return <main className="results"><MissionSteps active={3}/><section className="missionHeader"><button onClick={onReset}><ArrowLeft/> NUEVA MISIÓN</button><div><p className="kicker"><CircleDot/> ANÁLISIS COMPLETADO</p><h1>{result.filename}</h1><p>{result.kind==='fits'?'IMAGEN FITS · PERFIL DE INTENSIDAD':'SERIE DE DATOS · CURVA DE LUZ'}</p></div><div className="missionScore"><Gauge/><span>CALIDAD</span><b>{result.quality_score}</b><small>/ 100</small></div></section>
    <div className="responsible"><TriangleAlert/><div><b>Una anomalía no es un descubrimiento.</b><p>Estos resultados indican dónde mirar. Confirmar un fenómeno requiere más observaciones y revisión experta.</p></div></div>
    <SimpleExplanation result={result}/>
    <section className="signal"><div className="sectionTitle"><span>02</span><div><p className="kicker">MIRA LA EVIDENCIA</p><h2>La señal completa</h2></div><div className="legend"><i/> OBSERVACIÓN <i/> CANDIDATO</div></div><div className="chartWrap"><Plot data={[{x:result.x,y:result.y,type:'scatter',mode:'lines+markers',line:{color:'#ffffff',width:2},marker:{size:4,color:'#ffffff'},name:'Observación',hovertemplate:`${result.x_label}: %{x}<br>${result.y_label}: %{y}<extra></extra>`},{x:anomalyX,y:result.anomalies.map(item=>item.value),type:'scatter',mode:'markers',marker:{size:15,color:'#ff542e',symbol:'circle-open',line:{width:4}},name:'Candidato',hovertemplate:'CANDIDATO<br>valor: %{y}<extra></extra>'}]} layout={{autosize:true,height:430,paper_bgcolor:'transparent',plot_bgcolor:'transparent',font:{color:'#77818d',family:'Manrope, sans-serif'},margin:{l:65,r:25,t:30,b:60},xaxis:{title:{text:result.x_label.toUpperCase()},gridcolor:'#20252b',zerolinecolor:'#303840'},yaxis:{title:{text:result.y_label.toUpperCase()},gridcolor:'#20252b',zerolinecolor:'#303840'},showlegend:false,hoverlabel:{bgcolor:'#fff',font:{color:'#05070a'}}}} config={{responsive:true,displaylogo:false,modeBarButtonsToRemove:['lasso2d','select2d']}} useResizeHandler style={{width:'100%'}}/></div>
      <div className="candidateStrip"><div><TriangleAlert/><span><b>{result.anomalies.length} puntos requieren atención</b><small>Marcados en naranja sobre la gráfica</small></span></div>{result.anomalies.slice(0,4).map(item=><div className="candidate" key={item.index}><span>MUESTRA {item.index}</span><b>{format(item.value)}</b><small>{item.score}σ de distancia</small></div>)}</div>
    </section>
    {advanced&&<ScientificDetails result={result}/>}<Copilot result={result}/>
    <section className="nextMission"><div><Telescope/><span><small>TRAZABILIDAD Y REVISIÓN</small><h3>Conserva métodos, parámetros, resultados, hash y limitaciones</h3></span></div><button onClick={()=>downloadScientificReport(result)}><Download/> DESCARGAR INFORME</button></section>
  </main>
}

export default function App(){
  const input=useRef<HTMLInputElement>(null);const [result,setResult]=useState<AnalysisResult>();const [progress,setProgress]=useState(0);const [advanced,setAdvanced]=useState(false);const [showAI,setShowAI]=useState(false);const [showFits,setShowFits]=useState(false);const [showHelp,setShowHelp]=useState(false);const [options,setOptions]=useState<AnalysisOptions>({mode:'advanced',anomalyMethod:'robust_zscore',threshold:3.5})
  const statusQuery=useQuery({queryKey:['ai-status'],queryFn:api.aiStatus,refetchInterval:30000});const status=statusQuery.data??{configured:false,model:'gpt-5.6',reasoning_effort:'medium',key_origin:'sin configurar',message:'El motor local funciona sin clave.'}
  const upload=useMutation({mutationFn:(file:File)=>api.analyze(file,setProgress,{...options,mode:advanced?'advanced':'simple'}),onSuccess:setResult});const demo=useMutation({mutationFn:api.demo,onSuccess:setResult})
  const busy=upload.isPending||demo.isPending;const choose=(file:File)=>upload.mutate(file);const reset=()=>{setResult(undefined);upload.reset();demo.reset();setProgress(0)}
  return <div className="app"><Header advanced={advanced} setAdvanced={setAdvanced} aiConfigured={status.configured} onAISettings={()=>setShowAI(true)} onHelp={()=>setShowHelp(true)}/><input ref={input} hidden type="file" accept=".csv,.txt,.dat,.json,.fits,.fit,.fts" onChange={event=>event.target.files?.[0]&&choose(event.target.files[0])}/>{!result&&!busy&&<Landing onUpload={()=>input.current?.click()} onDemo={()=>demo.mutate()} onDrop={choose} onFitsLab={()=>setShowFits(true)} advanced={advanced} options={options} setOptions={setOptions}/>} {busy&&<Loading progress={progress} isDemo={demo.isPending}/>} {result&&<Results result={result} advanced={advanced} onReset={reset}/>} {showAI&&<AISettings status={status} onClose={()=>setShowAI(false)}/>} {showFits&&<FitsLab onClose={()=>setShowFits(false)}/>} {showHelp&&<HelpCenter onClose={()=>setShowHelp(false)}/>} {upload.error&&<div className="toast"><TriangleAlert/><span><b>No pudimos leer este archivo</b><small>Comprueba que tenga datos numéricos y un formato compatible.</small></span><button onClick={()=>upload.reset()}><X/></button></div>}<footer><Brand/><p>CIENCIA CLARA. DECISIONES HUMANAS.</p><span>ASTRODATA AI · 2026</span></footer></div>
}
