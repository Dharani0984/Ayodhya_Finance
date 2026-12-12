import {describe, expect, it} from 'vitest';
import {applicationReadinessState} from './applicationReadiness';

describe('server rule-registry readiness state',()=>{
  it('fails closed when the readiness request failed',()=>{
    expect(applicationReadinessState(null,'network error')).toMatchObject({canSubmit:false,required:0,error:'network error'});
  });
  it('fails closed for empty or incomplete server results',()=>{
    expect(applicationReadinessState({items:[],ready:true}).canSubmit).toBe(false);
    const result=applicationReadinessState({ready:false,items:[{rule_code:'EMPLOYER',label:'Employer name',tab:'Financial',field:'field-employer_name',done:false}]});
    expect(result).toMatchObject({canSubmit:false,completed:0,required:1});
    expect(result.items[0]).toMatchObject({label:'Employer name',tab:'Financial',field:'field-employer_name'});
  });
  it('enables submit only when a non-empty registry result is entirely complete',()=>{
    expect(applicationReadinessState({ready:true,items:[{done:true},{done:true}]})).toMatchObject({canSubmit:true,completed:2,required:2});
    expect(applicationReadinessState({ready:true,items:[{done:true},{done:false}]}).canSubmit).toBe(false);
  });
});
