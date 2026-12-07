import com.comsol.model.GeomFeature;
import com.comsol.model.GeomSequence;
import com.comsol.model.Model;
import com.comsol.model.ModelEntityImage;
import com.comsol.model.ModelNode;
import com.comsol.model.util.ModelUtil;
import java.util.ArrayList;
import java.util.List;

public class Tower4tGeometry {
  private static final String OUT = "C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/simulation/projects/tower_4t_geometry";
  private static final double[] TOWER = {0.63, 0.84, 0.85};
  private static final double[] BOX = {0.96, 0.78, 0.50};
  private static final double[] WHITE = {0.96, 0.95, 0.89};
  private static final double[] METAL = {0.29, 0.38, 0.49};

  static GeomFeature shape(GeomSequence g, String tag, String type, String label) {
    g.create(tag,type);
    GeomFeature f=g.feature(tag);
    f.label(label);
    return f;
  }

  static void color(GeomFeature f, double[] rgb) {
    f.set("selresult",true);
    f.set("selresultshow","all");
    f.set("color","custom");
    f.set("customcolor",rgb);
  }

  private static GeomFeature cylinder(GeomSequence g, String tag, String label, String r, String h, String z) {
    GeomFeature f=shape(g,tag,"Cylinder",label);
    f.set("r",r); f.set("h",h); f.set("pos",new String[]{"0","0",z});
    return f;
  }

  private static GeomFeature cone(GeomSequence g, String tag, String label, String r, String rt, String h, String z) {
    GeomFeature f=shape(g,tag,"Cone",label);
    f.set("specifytop","radius"); f.set("r",r); f.set("rtop",rt);
    f.set("h",h); f.set("pos",new String[]{"0","0",z});
    return f;
  }

  static GeomFeature block(GeomSequence g, String tag, String label, String[] size, String[] pos) {
    GeomFeature f=shape(g,tag,"Block",label); f.set("size",size); f.set("pos",pos);
    return f;
  }

  private static void union(GeomSequence g,String tag,String label,String... inputs) {
    GeomFeature f=shape(g,tag,"Union",label);
    f.selection("input").set(inputs); f.set("intbnd",false);
  }

  private static GeomFeature difference(GeomSequence g,String tag,String label,String in,String... tools) {
    GeomFeature f=shape(g,tag,"Difference",label);
    f.selection("input").set(in); f.selection("input2").set(tools);
    return f;
  }

  private static void parameters(Model m) {
    for(String[] p:new String[][]{
        {"tower_r","0.86[m]","Main outer radius, photo estimate"},
        {"body_h","1.79[m]","Straight body height"},
        {"shoulder_h","0.22[m]","Frustum shoulder height"},
        {"cap_h","0.09[m]","Top neck and cover height"},
        {"cap_r","0.27[m]","Top neck radius"},
        {"wall","12[mm]","Assumed tower wall thickness"},
        {"rib_depth","14[mm]","Approximate radial projection of reinforcing rings"},
        {"mount_z","1[m]","Device geometric center above tower bottom"},
        {"rx_distance","2[m]","From front wall toward receiver"},
        {"rx_height","0.9[m]","Provisional receiver height above floor"},
        {"rx_y","-tower_r-rx_distance","Receiver on the front centerline"}})
      m.param().set(p[0],p[1],p[2]);
    deviceParameters(m);
  }

  static void deviceParameters(Model m) {
    for(String[] p:new String[][]{
        {"box_side","0.30[m]","Placeholder sealed cube outer side"},
        {"box_wall","8[mm]","Placeholder cube shell thickness"},
        {"can_base_r","0.075[m]","Placeholder lower cylinder outer radius"},
        {"can_upper_r","0.060[m]","Placeholder upper cylinder outer radius"},
        {"can_base_h","0.22[m]","Placeholder lower cylinder height"},
        {"can_upper_h","0.27[m]","Placeholder upper cylinder height"},
        {"can_wall","4[mm]","Placeholder can shell thickness"},
        {"can_bottom","mount_z-(can_base_h+can_upper_h)/2","Center the combined outer envelope at mount_z"}})
      m.param().set(p[0],p[1],p[2]);
  }

  private static void tower(GeomSequence g,boolean cut) {
    cylinder(g,"body","Straight cylindrical tower","tower_r","body_h","0");
    cone(g,"shoulder","Sloped tower shoulder","tower_r","cap_r","shoulder_h","body_h");
    cylinder(g,"cap","Sealed top neck and cover","cap_r","cap_h","body_h+shoulder_h");
    List<String> exterior=new ArrayList<>(List.of("body","shoulder","cap"));
    for(int i=0;i<9;i++) {
      String id="rib"+(i+1);
      cylinder(g,id,"Reinforcement ring "+(i+1),"tower_r+rib_depth","15[mm]","0.20[m]+"+i+"*0.176[m]");
      exterior.add(id);
    }
    union(g,"towerOuter","Tower exterior",exterior.toArray(new String[0]));
    cylinder(g,"bodyAir","Straight interior cavity","tower_r-wall","body_h-wall","wall");
    cone(g,"shoulderAir","Shoulder interior cavity","tower_r-wall","cap_r-wall","shoulder_h","body_h");
    cylinder(g,"capAir","Neck cavity","cap_r-wall","cap_h-wall","body_h+shoulder_h");
    union(g,"cavity","Closed tower cavity","bodyAir","shoulderAir","capAir");
    if(!cut) {
      color(difference(g,"towerShell","Closed water tower shell","towerOuter","cavity"),TOWER);
    } else {
      block(g,"towerCut","Preview cut toward receiver",
          new String[]{"2*tower_r+0.2[m]","tower_r+0.1[m]","body_h+shoulder_h+cap_h+0.2[m]"},
          new String[]{"-tower_r-0.1[m]","-tower_r-0.1[m]","-0.1[m]"});
      color(difference(g,"towerShell","Tower shell, cutaway preview only","towerOuter","cavity","towerCut"),TOWER);
    }
  }

  static void cube(GeomSequence g,boolean cut) {
    block(g,"cubeOuter","Plastic cube outside",
        new String[]{"box_side","box_side","box_side"},
        new String[]{"-box_side/2","-box_side/2","mount_z-box_side/2"});
    block(g,"cubeInner","Sealed internal cavity",
        new String[]{"box_side-2*box_wall","box_side-2*box_wall","box_side-2*box_wall"},
        new String[]{"-box_side/2+box_wall","-box_side/2+box_wall","mount_z-box_side/2+box_wall"});
    if(cut) {
      block(g,"cubeCut","Preview opening",
          new String[]{"box_side+20[mm]","box_side/2+10[mm]","box_side+20[mm]"},
          new String[]{"-box_side/2-10[mm]","-box_side/2-10[mm]","mount_z-box_side/2-10[mm]"});
    }
    color(difference(g,"cubeShell","Sealed plastic cube shell","cubeOuter",
        cut?new String[]{"cubeInner","cubeCut"}:new String[]{"cubeInner"}),BOX);
    block(g,"plate","Metal plate opposite needle",
        new String[]{"0.60*box_side","0.60*box_side","box_side/100"},
        new String[]{"-0.30*box_side","-0.30*box_side","mount_z-0.23*box_side"});
    color(g.feature("plate"),METAL);
    cylinder(g,"needleStem","Needle shank","box_side/50","0.22*box_side","mount_z+0.13*box_side");
    cone(g,"needleTip","Needle tip facing plate","box_side/50","0","0.12*box_side","mount_z+0.13*box_side")
        .set("axis",new double[]{0,0,-1});
    union(g,"needle","Needle directed toward plate","needleStem","needleTip");
    color(g.feature("needle"),new double[]{0.68,0.34,0.16});
  }

  static void can(GeomSequence g) {
    cylinder(g,"canBase","Lower casing outside","can_base_r","can_base_h","can_bottom");
    cylinder(g,"canBaseVoid","Lower casing cavity","can_base_r-can_wall","can_base_h-2*can_wall","can_bottom+can_wall");
    color(difference(g,"lowerShell","Lower cylindrical casing","canBase","canBaseVoid"),WHITE);
    cylinder(g,"canTop","Upper casing outside","can_upper_r","can_upper_h","can_bottom+can_base_h");
    cylinder(g,"canTopVoid","Upper casing cavity","can_upper_r-can_wall","can_upper_h-2*can_wall","can_bottom+can_base_h+can_wall");
    color(difference(g,"upperShell","Upper cylindrical casing","canTop","canTopVoid"),WHITE);
    color(cylinder(g,"collar","Dark exterior joint band","can_base_r+2[mm]","18[mm]","can_bottom+can_base_h-9[mm]"),
        new double[]{0.16,0.19,0.22});
    // Remove the core of the joint band so the casings retain their separate geometry.
    cylinder(g,"collarTool","Band opening","can_base_r","18[mm]","can_bottom+can_base_h-9[mm]");
    color(difference(g,"collarRing","Exterior joint band","collar","collarTool"),new double[]{0.16,0.19,0.22});
  }

  private static void receiver(GeomSequence g,boolean marker) {
    GeomFeature p=shape(g,"rx","Point","Receiver point: 2 m from front wall");
    p.set("p",new String[]{"0","rx_y","rx_height"}); p.set("selresult",true);
    if(marker) {
      GeomFeature s=shape(g,"marker","Sphere","Receiver location marker (preview only)");
      s.set("r","55[mm]"); s.set("pos",new String[]{"0","rx_y","rx_height"});
      color(s,new double[]{0.87,0.20,0.10});
    }
  }

  private static Model build(String tag,boolean square,boolean cut,boolean detail) {
    Model m=ModelUtil.create(tag);
    parameters(m);
    m.component().create("comp1",true);
    GeomSequence g=m.component("comp1").geom().create("geom1",3);
    g.lengthUnit("m");
    if(!detail) tower(g,cut);
    if(square) cube(g,cut); else can(g);
    if(!detail) receiver(g,cut);
    g.run();
    return m;
  }

  private static ModelNode camera(Model m,boolean detail,boolean square) {
    ModelNode c=m.component("comp1");
    String v=c.view().tags()[0];
    double[] pos=detail?new double[]{0.70,-1.8,square?1.78:1.43}:new double[]{6.2,-7.6,4.5};
    double[] target=detail?new double[]{0,0,1}:new double[]{0,-1.12,0.99};
    c.view(v).camera().set("projection","orthographic");
    c.view(v).camera().set("position",pos); c.view(v).camera().set("target",target);
    c.view(v).camera().set("up",new double[]{0,0,1});
    c.view(v).camera().set("orthoscale",detail?(square?0.73:0.94):5.15);
    return c;
  }

  private static void preview(boolean square,boolean detail,String file) throws Exception {
    Model m=build("Preview",square,true,detail);
    ModelNode c=camera(m,detail,square);
    exportImage(c,OUT+"/"+file,detail?"1100":"1500");
    ModelUtil.remove("Preview");
  }

  static void exportImage(ModelNode c,String file,String width) throws Exception {
    ModelEntityImage im=c.geom("geom1").image();
    im.set("view",c.view().tags()[0]); im.set("zoomextents",false);
    im.set("showgrid",false); im.set("grid",false);
    im.set("showselection",true); im.set("showmaterial",false);
    im.set("drawmode","on"); im.set("background","color");
    im.set("customcolor",new double[]{1,1,1}); im.set("size","manualweb");
    im.set("widthpx",width); im.set("heightpx","1100");
    im.set("pngfilename",file); im.export();
  }

  static void verifyGeometry(Model m,String... solids) {
    ModelNode c=m.component("comp1");
    for(String s:solids) {
      int n=c.selection("geom1_"+s+"_dom").entities(3).length;
      if(n!=1) throw new IllegalStateException(s+" expected one solid, found "+n);
    }
    if(c.selection("geom1_rx_pnt").entities(0).length!=1 || m.study().tags().length!=0
        || c.physics().tags().length!=0)
      throw new IllegalStateException("Expected one receiver and geometry only");
  }

  private static void verify(Model m,String... solids) {
    verifyGeometry(m,solids);
    double r=m.param().evaluate("tower_r"), wall=m.param().evaluate("wall");
    double capacity=Math.PI*Math.pow(r-wall,2)*(m.param().evaluate("body_h")-wall);
    System.out.println("VERIFIED "+m.label()+": straight cavity "+capacity+" m3; receiver=(0,"
        +m.param().evaluate("rx_y")+","+m.param().evaluate("rx_height")+") m");
  }

  public static void main(String[] args) throws Exception {
    for(boolean square:new boolean[]{true,false}) {
      String slug=square?"cube":"dual_cylinder";
      Model m=build("Tower",square,false,false);
      m.modelPath(OUT); m.label("tower_4t_"+slug+".mph");
      m.title(square?"4 t water tower - sealed cube":"4 t water tower - dual-cylinder casing");
      m.description("Parametric geometry only. Receiver distance is from tower wall. Cutaways are separate images.");
      verify(m,square?new String[]{"towerShell","cubeShell","needle","plate"}:
          new String[]{"towerShell","lowerShell","upperShell","collarRing"});
      camera(m,false,square);
      m.save(OUT+"/"+m.label());
      ModelUtil.remove("Tower");
      preview(square,false,slug+"_scene.png");
      preview(square,true,slug+"_detail.png");
    }
    System.out.println("TWO_GEOMETRIES_SAVED");
  }
}
