// Brass station clock. Each hold corresponds to an increasingly early return.
settings_update({width:1920,height:1080,fps:12,duration:6,samples:8,tonemap:"aces",exposure:0.64,shutter:0.12,ao:1.5,ao_distance:0.19,contact_shadows:1,grain:0,bloom:0.024,vignette:0,sharpen:0.12})
world_update({background:"transparent",color_top:"#695943",color_bottom:"#182235",ground:false,env_intensity:0.52})
let brass=material_add({base_color:"#e0a45a",metallic:0.77,roughness:0.26})
let dark=material_add({base_color:"#241714",metallic:0.5,roughness:0.38})
let ivory=material_add({base_color:"#ffe5b6",roughness:0.73,emissive:"#ffdeaa",emissive_strength:0.32})
let blue=material_add({base_color:"#151922",roughness:0.38,metallic:0.35})
let hand=material_add({base_color:"#bd460d",roughness:0.35,metallic:0.25})
repeat 7 as i {
    let d=[[2.24,0.48,-0.2,dark.id],[2.20,0.16,0.018,brass.id],[2.125,0.12,0.093,blue.id],[2.07,0.09,0.128,brass.id],[2,0.075,0.143,dark.id],[1.966,0.045,0.168,brass.id],[1.925,0.05,0.162,ivory.id]][i]
    object_add({material:d[3],rotation:[90,0,0],position:[0,0,d[2]],shape:{type:"cylinder",radius:d[0],height:d[1],bevel:0.018,segments:144}})
}
repeat 60 as i {
    let a=i*pi/30
    let big=(i%5)==0
    if big {
        object_add({material:blue.id,position:[1.675*sin(a),1.675*cos(a),0.195],rotation:[0,0,-i*6],shape:{type:"box",size:[0.096,0.35,0.024],radius:0.01}})
        object_add({material:brass.id,position:[2.156*sin(a),2.156*cos(a),0.112],shape:{type:"sphere",radius:0.038,segments:12}})
    } else {
        object_add({material:dark.id,position:[1.802*sin(a),1.802*cos(a),0.194],rotation:[0,0,-i*6],shape:{type:"box",size:[0.02,0.096,0.014]}})
    }
}
let hour=object_add({name:"Hour"})
let minute=object_add({name:"Minute"})
object_add({material:blue.id,parent:hour.id,position:[0,0.46,0.246],shape:{type:"box",size:[0.128,1.45,0.051],radius:0.025}})
object_add({material:brass.id,parent:hour.id,position:[0,0.65,0.273],shape:{type:"box",size:[0.025,0.83,0.01]}})
object_add({material:hand.id,parent:minute.id,position:[0,0.64,0.328],shape:{type:"box",size:[0.071,2.03,0.042],radius:0.018}})
object_add({material:hand.id,parent:minute.id,position:[0,-0.32,0.328],rotation:[90,0,0],shape:{type:"cylinder",radius:0.085,height:0.04,segments:36}})
object_add({material:brass.id,rotation:[90,0,0],position:[0,0,0.318],shape:{type:"cylinder",radius:0.145,height:0.2,bevel:0.02,segments:48}})
object_add({material:blue.id,rotation:[90,0,0],position:[0,0,0.416],shape:{type:"cylinder",radius:0.076,height:0.04,bevel:0.016,segments:36}})
animate({target:hour.id,property:"rotation_euler",end:6,steps:144},[0,0,-135+7.5*smoothstep(0.93,1.25,t)+16.5*smoothstep(2.04,2.38,t)+42.5*smoothstep(3.16,3.54,t)+158*smoothstep(4.88,5.37,t)])
animate({target:minute.id,property:"rotation_euler",end:6,steps:144},[0,0,-180+90*smoothstep(0.93,1.25,t)+198*smoothstep(2.04,2.38,t)+510*smoothstep(3.16,3.54,t)+96*smoothstep(4.88,5.37,t)])
object_add({position:[-3.1,3.2,4.2],look_at:[0,0,0],light:{type:"area",intensity:265,color:"#ffdfb7",size:[2.4,2.6]}})
object_add({position:[4,-0.7,2.3],look_at:[0,0,0],light:{type:"area",intensity:105,color:"#ffe3ba",size:[1,3]}})
let cam=object_add({position:[0,0,16],camera:{orthographic:true,ortho_height:5.2}})
camera_set_active({camera:cam.id})
