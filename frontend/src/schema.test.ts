import {describe,expect,it} from 'vitest'
import {analysisSchema} from './schema'

describe('contrato científico',()=>{
  it('rechaza hashes truncados y puntuaciones imposibles',()=>{
    const invalid={id:'bad',filename:'curve.csv',sha256:'123',size_bytes:1,kind:'table',columns:[],x_label:'x',y_label:'y',x:[],y:[],stats:{count:0,valid:0,missing:0,mean:0,median:0,std:0,minimum:0,maximum:0},anomalies:[],quality_score:120,period_candidate:null,warnings:[],diagnostics:{}}
    expect(analysisSchema.safeParse(invalid).success).toBe(false)
  })
})
