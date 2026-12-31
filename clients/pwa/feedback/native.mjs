import {createElement as h} from 'react';
import {View,Text,ActivityIndicator,Pressable} from 'react-native';
import {feedbackModel} from './model.mjs';
/** Native renderer shares all state/progress rules with web; no DOM dependency. */
export function TaskFeedback(props) {
  const m=feedbackModel(props);
  const ink=props.color?{color:props.color}:undefined;
  return h(View,{style:{padding:12,gap:8},accessibilityLabel:m.label},
    h(Text,{accessibilityLiveRegion:'polite',style:[{fontWeight:'600'},ink]},m.label),
    m.detail&&h(Text,{style:ink},m.detail),
    m.busy&&(m.progress?h(View,{accessibilityRole:'progressbar',accessibilityValue:{min:0,max:m.progress.total,now:m.progress.completed}},h(Text,{style:ink},m.progressText)):h(ActivityIndicator,{accessibilityLabel:m.label,color:props.color})),
    m.failure&&h(Text,{accessibilityRole:m.alert?'alert':'text',style:ink},m.failure),
    m.recovery&&h(Text,{style:ink},m.recovery),m.preservation&&h(Text,{style:ink},m.preservation),
    m.result&&h(Text,{style:ink},m.state==='completed'?m.result:`${m.resultLabel}\n\n${m.result}`),
    ...m.actions.map(a=>h(Pressable,{key:a.id,accessibilityRole:'button',accessibilityState:{disabled:a.disabled},disabled:a.disabled,onPress:a.run,style:{minHeight:44,justifyContent:'center',padding:8,borderWidth:1,borderRadius:6,borderColor:props.color}},h(Text,{style:ink},a.label))));
}
