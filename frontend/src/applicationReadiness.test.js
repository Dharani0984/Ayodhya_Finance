import {describe,expect,it} from 'vitest';
import {buildSalesSubmissionReadiness} from './applicationReadiness';

describe('sales submission readiness',()=>{
  const configuration={required_sections:['borrower','loan_details'],required_documents:['employment_id'],fields:[
    {key:'employer_name',label:'Employer name',required:true},
    {key:'employment_start_date',label:'Current employment start date',required:true},
  ],application_stage:{sections:{employment_income:{mandatory_fields:['employer_name','employer_type','employment_since']}}}};
  it('shows missing employment fields in Financial and routes to the corresponding input',()=>{
    const items=buildSalesSubmissionReadiness({configuration,productFields:{},sections:{}});
    expect(items.find(item=>item.id==='product-employer_name')).toMatchObject({label:'Employer name',tab:'Financial',field:'field-employer_name',done:false});
    expect(items.find(item=>item.id==='product-employment_start_date')).toMatchObject({tab:'Financial',field:'field-employment_since',done:false});
    expect(items.find(item=>item.id==='section-field-employment_income-employer_type')).toMatchObject({label:'Employer type',tab:'Financial',field:'field-employer_type',done:false});
    expect(items.find(item=>item.id==='document-employment_id')).toMatchObject({tab:'Documents',field:'document-category',done:false});
  });
  it('marks saved product fields and complete sections Done while keeping open queries blocking',()=>{
    const items=buildSalesSubmissionReadiness({configuration,
      productFields:{employer_name:'Ayodhya Finance',employment_start_date:'2024-01-01'},
      sections:{borrower:{completion_status:'COMPLETE'},loan_details:{completion_status:'COMPLETE'},
        employment_income:{completion_status:'COMPLETE',payload:{employer_name:'Ayodhya Finance',employer_type:'Company',employment_since:'2024-01-01'}}},
      documents:[{category:'employment_id',review_status:'PENDING'}],
      queries:[{status:'OPEN'}]});
    expect(items.filter(item=>item.id!=='queries').every(item=>item.done)).toBe(true);
    expect(items.find(item=>item.id==='queries')).toMatchObject({tab:'Query',done:false});
  });
});
