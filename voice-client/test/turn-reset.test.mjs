import test from 'node:test';
import assert from 'node:assert/strict';
import { createXiaozhiAudioPipeline } from '../src/audio-pipeline.mjs';

test('actual mature FIR/Opus: resetting capture drops incomplete old turn',async()=>{
  const p=await createXiaozhiAudioPipeline(48000);
  try{
    const first=new Float32Array(48000).fill(.1);
    assert.equal(p.pushInput(first.subarray(0,1100)).length,0);
    p.resetCapture();
    let count=0;
    for(let i=0;i<first.length;i+=128)count+=p.pushInput(first.subarray(i,i+128)).length;
    assert.equal(count,16);
    assert.equal(p.finish().length,1);
    assert.throws(()=>p.resetCapture(),/finished/);
  }finally{p.close();}
});
