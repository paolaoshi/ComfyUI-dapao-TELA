// Preserve each native widget. In particular the order, value and links still belong to LiteGraph.
const saved=new WeakMap();
export function visibleWhen(node,name,visible){
    const w=node?.widgets?.find(x=>x.name===name);
    if(!w)return;
    const original=saved.get(w);
    if(!visible&&!original){
        saved.set(w,{type:w.type,compute:w.computeSize});
        w.type="hidden";
        w.computeSize=()=>[0,-4];
    }else if(visible&&original){
        w.type=original.type;
        if(original.compute===undefined)delete w.computeSize;
        else w.computeSize=original.compute;
        saved.delete(w);
    }else return;
    node.setDirtyCanvas?.(true,true);
}
