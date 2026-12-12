const fieldAliases = {
  employment_start_date: 'employment_since',
  gross_monthly_salary: 'gross_salary',
  net_monthly_salary: 'net_salary',
  salary_account_bank: 'salary_bank_name',
};
const employmentProductAliases = Object.fromEntries(Object.entries(fieldAliases).map(([product,section])=>[section,product]));

export function buildSalesSubmissionReadiness({configuration={}, productFields={}, sections={}, queries=[], documents=[]}={}) {
  const items=[];
  for(const field of configuration.fields||[]) {
    if(!field.required) continue;
    const value=productFields[field.key];
    items.push({id:`product-${field.key}`,label:field.label||field.key,tab:'Financial',
      field:`field-${fieldAliases[field.key]||field.key}`,
      done:value!==undefined&&value!==null&&String(value).trim()!==''});
  }
  const employmentFields=configuration.application_stage?.sections?.employment_income?.mandatory_fields||[];
  const employmentPayload=sections.employment_income?.payload||{};
  for(const key of employmentFields){
    const productKey=employmentProductAliases[key]||key;
    const value=employmentPayload[key]??productFields[productKey];
    const label=(configuration.fields||[]).find(field=>field.key===productKey)?.label||key.replaceAll('_',' ').replace(/^./,letter=>letter.toUpperCase());
    items.push({id:`section-field-employment_income-${key}`,label,tab:'Financial',field:`field-${key}`,
      done:value!==undefined&&value!==null&&String(value).trim()!==''});
  }
  for(const sectionCode of configuration.required_sections||[]) {
    const tab=sectionCode==='borrower'?'Borrower':'Financial';
    const field=sectionCode==='borrower'?'field-full_name':sectionCode==='loan_details'?'field-requested_amount':null;
    items.push({id:`section-${sectionCode}`,label:`${sectionCode.replaceAll('_',' ')} section`,tab,field,
      done:sections[sectionCode]?.completion_status==='COMPLETE'});
  }
  for(const code of configuration.required_documents||[]) {
    items.push({id:`document-${code}`,label:code.replaceAll('_',' '),tab:'Documents',field:'document-category',
      done:documents.some(document=>document.category===code&&document.review_status!=='REJECTED')});
  }
  if(queries.some(item=>item.status==='OPEN')) items.push({id:'queries',label:'Resolve open application queries',tab:'Query',field:null,done:false});
  return items;
}
