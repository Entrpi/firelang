// A miniature of the 100 delivery points in postman.fire. The lens rises to the map.
settings_update({width:1920,height:1080,fps:12,duration:3,samples:8,tonemap:"aces",exposure:0.6,shutter:0.22,ao:1.5,ao_distance:0.26,contact_shadows:1,grain:0,bloom:0.085,vignette:0.18,sharpen:0.15})
world_update({background:"solid",color_top:"#111925",color_bottom:"#091526",ground:false,env_intensity:0.7})
let tile=material_add({base_color:"#723829",roughness:0.64})
let slate=material_add({base_color:"#304052",roughness:0.56})
let paper=material_add({base_color:"#d7bd9c",roughness:0.8})
let ebonite=material_add({base_color:"#101215",roughness:0.66})
let brass=material_add({base_color:"#e0a45a",metallic:0.68,roughness:0.3})
let coal=material_add({base_color:"#18181f",roughness:0.6})
let amber=material_add({base_color:"#f27a23",emissive:"#ff9d3c",emissive_strength:3.1})
let pine=material_add({base_color:"#21403e",roughness:0.76})
object_add({material:ebonite.id,position:[0,-0.56,0],shape:{type:"box",size:[80,0.28,80]}})
repeat 3 as i {
    let d=[[14.92,-0.34,8.85,coal.id],[14.9,-0.225,8.84,brass.id],[14.84,-0.111,8.76,ebonite.id]][i]
    object_add({material:d[3],position:[0,d[1],0],shape:{type:"box",size:[d[0],0.22,d[2]],radius:0.074,segments:4}})
}
repeat 100 as i {
    let x=((i%10)*14+(i*17+i*i*13)%7-66)*0.1
    let z=(floor(i/10)*8+(i*i*7+i*31)%5-38)*0.1
    let h=0.32+0.044*((i*13)%7)
    let home=object_add({position:[x,0,z],rotation:[0,((i*17)%6-3)*8,0]})
    object_add({material:paper.id,parent:home.id,position:[0,h/2,0],shape:{type:"box",size:[0.41,h,0.3],radius:0.012,segments:2}})
    object_add({material:slate.id,parent:home.id,position:[0,0.105,0.15],shape:{type:"box",size:[0.088,0.21,0.012]}})
    object_add({material:coal.id,parent:home.id,position:[0.127,h+0.113,0],shape:{type:"box",size:[0.064,0.31,0.072]}})
    repeat 2 as j {
        let dir=2*j-1
        let roof=[tile.id,slate.id,slate.id,coal.id,slate.id][i%5]
        object_add({material:roof,parent:home.id,position:[0,h+0.046,dir*0.094],rotation:[dir*39,0,0],shape:{type:"box",size:[0.488,0.047,0.263],radius:0.011,segments:2}})
        object_add({material:amber.id,parent:home.id,position:[dir*0.124,h-0.14,0.153],shape:{type:"box",size:[0.067,0.111,0.012]}})
    }
    object_add({material:brass.id,position:[x,0.006,z+0.23],shape:{type:"cylinder",radius:0.058,height:0.012,segments:14}})
    if i%3!=0 {
        object_add({material:pine.id,position:[x+0.38,0.124,z],shape:{type:"sphere",radius:0.15,segments:9},scale:[0.73,1.86,0.73]})
    }
}
object_add({position:[-6,4,1],look_at:[0,0,0],light:{type:"area",intensity:790,color:"#ffba78",size:[4,2]}})
object_add({position:[5,4,-5],look_at:[0,0,0],light:{type:"area",intensity:1230,color:"#9cb9fd",size:[4,2]}})
object_add({position:[5,3,6],look_at:[0,0,0],light:{type:"area",intensity:835,color:"#ffbd79",size:[3,1]}})
let crane=object_add({name:"Crane"})
let cam=object_add({parent:crane.id,position:[0,0,24],camera:{orthographic:true,ortho_height:10}})
animate({target:crane.id,property:"rotation_euler",end:3,steps:72},[-20-70*smoothstep(0,0.96,u),-23+23*smoothstep(0,0.83,u),0])
camera_set_active({camera:cam.id})
