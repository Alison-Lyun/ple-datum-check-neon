# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Bind public MCP arguments, including typed requests and schema references."""
import re
from taskbridge import MCPClient

def unique(items):
    x,=items
    return x

def normalize(name):
    return re.sub('[^a-z0-9]','',name.lower())

def request_schema(tool):
    root=tool['inputSchema']
    props=root.get('properties',{})
    wrapper=next(iter(props)) if len(props)==1 else ''
    if wrapper not in ('input','request','params'):return None,root
    node=props[wrapper]
    for _ in range(6):
        if 'properties' in node:return wrapper,node
        if 'allOf' in node:node=unique(node['allOf'])
        elif 'anyOf' in node:node=unique(x for x in node['anyOf'] if x.get('type')!='null')
        else:
            path=node.get('$ref','')
            if not path.startswith('#/'):raise ValueError('unsupported request schema')
            node=root
            for part in path[2:].split('/'):node=node[part]
    raise ValueError('unresolved schema')

def bind(tool,params):
    wrapper,schema=request_schema(tool)
    body={}
    for name,prop in schema.get('properties',{}).items():
        k=normalize(name)
        if k not in params:continue
        x=params[k]
        if prop.get('type')=='integer':
            x=int(x)
            if k in ('pagesize','limit'):x=min(x,prop.get('maximum',x))
        elif prop.get('type')=='string':x=str(x)
        body[name]=x
    if not set(schema.get('required',[]))<=body.keys():raise ValueError('missing argument')
    return ({wrapper:body} if wrapper else body),{normalize(k) for k in body}

async def discover(session):
    result=[]
    for service in session.mcp_servers:
        api=MCPClient(session,service['url'],timeout_sec=35)
        await api.initialize()
        result.extend((api,t) for t in await api.list_tools(max_pages=6))
    return result

def resolve(registry,provider,operation):
    return unique((api,t) for api,t in registry if normalize(provider) in normalize(t['name']) and normalize(t['name']).endswith(normalize(operation)))
