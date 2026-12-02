import {spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
const args=process.argv.slice(2);let host='0.0.0.0',port='3000';
for(let i=0;i<args.length;i++){if(args[i]==='--host'&&args[i+1])host=args[++i];else if(args[i]==='--port'&&args[i+1])port=args[++i];else if(args[i].startsWith('--host='))host=args[i].slice(7);else if(args[i].startsWith('--port='))port=args[i].slice(7)}
if(!/^\d+$/.test(port)||Number(port)<1||Number(port)>65535)throw Error('Invalid port');
const python=existsSync('.venv/bin/python')?'.venv/bin/python':'.venv/Scripts/python.exe';
const child=spawn(python,['-m','uvicorn','gridform.api:create_app','--factory','--host',host,'--port',port],{stdio:'inherit'});
for(const signal of['SIGINT','SIGTERM'])process.on(signal,()=>child.kill(signal));
child.on('error',error=>{console.error(error.message);process.exitCode=1});
child.on('exit',code=>{process.exitCode=code??1});
