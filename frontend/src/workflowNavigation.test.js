import {describe, expect, it} from 'vitest';
import {getConfiguredMenuSubmenus, getConfiguredStageMenus} from './workflowNavigation';

describe('workflow configured case navigation',()=>{
  it('shows only active stage menus in configured order without a static fallback',()=>{
    const stage={menus:[
      {code:'documents',screen_key:'Documents',label:'Documents',sort_order:2,active:true},
      {code:'borrower',screen_key:'Borrower',label:'Borrower',sort_order:1,active:true},
      {code:'fees',screen_key:'Fees',label:'Fees',sort_order:3,active:false},
    ]};
    expect(getConfiguredStageMenus(stage).map(item=>item.code)).toEqual(['borrower','documents']);
    expect(getConfiguredStageMenus({})).toEqual([]);
  });

  it('shows only active configured menu children in their saved order',()=>{
    const menu={submenus:[
      {code:'address',label:'Address',sort_order:2,active:true},
      {code:'business',label:'Business',sort_order:1,active:true},
      {code:'images',label:'Images',sort_order:3,active:false},
    ]};
    expect(getConfiguredMenuSubmenus(menu).map(item=>item.code)).toEqual(['business','address']);
    expect(getConfiguredMenuSubmenus({})).toEqual([]);
  });
});
