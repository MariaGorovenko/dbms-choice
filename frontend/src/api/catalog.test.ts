import { describe, expect, it, vi } from 'vitest'
import { api } from './client'
import { catalogApi } from './catalog'
import { valuePayload } from '../features/catalog/model'
vi.mock('./client',()=>({api:{get:vi.fn(),post:vi.fn(),patch:vi.fn(),put:vi.fn(),delete:vi.fn()}}))
describe('catalog API',()=>{
  it('loads all pages of criteria',async()=>{vi.mocked(api.get).mockReset().mockResolvedValueOnce({data:Array.from({length:100},(_,i)=>({id:String(i)}))}).mockResolvedValueOnce({data:[{id:'100'}]});expect(await catalogApi.criteria()).toHaveLength(101);expect(api.get).toHaveBeenLastCalledWith('/criteria',{signal:undefined,params:{limit:100,offset:100}})})
  it('writes false and clears old typed values explicitly',async()=>{const body=valuePayload('boolean','false','','');vi.mocked(api.put).mockResolvedValueOnce({data:{id:'v'}});await catalogApi.putValue('d','c',body);expect(api.put).toHaveBeenCalledWith('/dbms/d/values/c',body)})
  it('deletes only the requested characteristic',async()=>{vi.mocked(api.delete).mockResolvedValueOnce({});await catalogApi.deleteValue('d','c');expect(api.delete).toHaveBeenCalledWith('/dbms/d/values/c')})
})
