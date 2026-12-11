import pytest
from gridform import imports, project_solve
from gridform.projects import ProjectState
from gridform.network import build_network


def state(n):
 return ProjectState(network_id='five_house_v1', assumption='default', requests=[{'id':f'R{i}', 'kind':'ev','bus_id':'house_5','p_kw':11} for i in range(n)])


@pytest.mark.parametrize('n,ready',[(0,False),(12,True),(13,False)])
def test_readiness_keeps_the_complete_backlog(n,ready):
 s=state(n); before=s.model_dump();out=project_solve.readiness(s)
 assert out['open']==n and out['total']==n and out['ready']==ready
 assert s.model_dump()==before


def test_decisions_and_reopened_requests_count_together():
 s=state(13).model_copy(update={'decisions':{'R0':{'key':'reject'}}})
 assert project_solve.readiness(s)['ready']
 assert not project_solve.readiness(s,['R0'])['ready']
 with pytest.raises(ValueError):project_solve.readiness(s,['missing'])


@pytest.mark.parametrize('table,field,value',[('bus','vn_kv',float('nan')),('line','max_i_ka',0),('trafo','sn_mva',-1)])
def test_quality_reports_source_ids_and_does_not_repair(table,field,value):
 net=build_network('five_house_v1');idx=net[table].index[0];net[table].at[idx,field]=value;report=[]
 with pytest.raises(imports.ImportRejected):imports._quality(net,report)
 assert any(f'{table}[{idx}].{field}' in row['found'] and row['level']=='block' for row in report)
 if value==value:assert net[table].at[idx,field]==value


def test_duplicate_labels_are_explained_without_renaming():
 net=build_network('five_house_v1');net.bus['name']='same';report=[]
 imports._quality(net,report)
 assert any(row['check']=='Equipment labels' and row['level']=='warn' for row in report)
 assert (net.bus['name']=='same').all()


def test_oversized_solve_reports_workload_without_changing_saved_requests(tmp_path):
 from gridform.api import create_app
 from test_grid_projects import signed_up, created
 app=create_app(tmp_path/'requests.sqlite3');client=signed_up(app)
 detail=created(client,network_id='five_house_v1',assumption='default');pid=detail['project']['id']
 saved=state(13).model_dump(mode='json')
 saved['steps']=[{'n':0,'kind':'original','title':'Original grid','note':''}, {'n':1,'kind':'requests','title':'Requests added','note':''}]
 response=client.post(f'/api/grid-projects/{pid}/versions',json={'base':0,'note':'Add requests','state':saved})
 assert response.status_code==201,response.text
 before=client.get(f'/api/grid-projects/{pid}').json()
 response=client.post(f'/api/grid-projects/{pid}/solve',json={'version':1})
 assert response.status_code==422
 error=response.json()['error']
 assert error['code']=='planning_limit' and error['open']==13 and error['limit']==12
 assert client.get(f'/api/grid-projects/{pid}').json()==before
