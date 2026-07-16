import {describe,expect,it} from 'vitest'
import {HELP_ARTICLES,HELP_CATEGORIES,searchHelp} from './helpContent'

describe('advanced help center',()=>{
  it('covers every category in both languages',()=>{
    for(const language of ['es','en'] as const){
      expect(HELP_ARTICLES[language].length).toBeGreaterThanOrEqual(18)
      for(const category of HELP_CATEGORIES[language]){
        expect(HELP_ARTICLES[language].some(article=>article.category===category.id)).toBe(true)
      }
    }
  })

  it('keeps all quick-path articles available',()=>{
    for(const id of ['first-mission','ccd-calibration','ai-setup']){
      expect(HELP_ARTICLES.es.some(article=>article.id===id)).toBe(true)
      expect(HELP_ARTICLES.en.some(article=>article.id===id)).toBe(true)
    }
  })

  it('searches titles, procedures, and scientific keywords',()=>{
    expect(searchHelp('es','Photutils').map(article=>article.id)).toContain('source-photometry')
    expect(searchHelp('es','baricéntrica').map(article=>article.id)).toContain('wcs-bjd')
    expect(searchHelp('en','barycenter').map(article=>article.id)).toContain('wcs-bjd')
    expect(searchHelp('en','OpenAI','ai').map(article=>article.id)).toContain('ai-setup')
  })

  it('provides genuinely translated English guidance',()=>{
    const calibration=HELP_ARTICLES.en.find(article=>article.id==='ccd-calibration')
    expect(calibration?.title).toBe('Bias, dark, and flat calibration')
    expect(calibration?.body.join(' ')).toContain('thermal current')
    expect(calibration?.steps.join(' ')).toContain('science frames')
  })
})
