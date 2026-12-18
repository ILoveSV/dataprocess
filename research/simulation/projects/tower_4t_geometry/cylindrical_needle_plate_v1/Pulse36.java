import com.comsol.model.GeomSequence;
import com.comsol.model.Model;
import com.comsol.model.ModelNode;
import com.comsol.model.util.ModelUtil;
import java.util.ArrayList;
import java.util.Arrays;

public class Pulse36 {
  static final String OUT=CylindricalNeedlePlate.OUT;
  static final String[] DEVICE={"wideShell","narrowShell","wideCap","joint","narrowCap","plateMount","needleHolder","plate","needle"};
  static final double K=6*Math.PI*8.8541878128e-12*1e-6;

  static void select(com.comsol.model.GeomFeature f) {
    f.set("selresult",true); f.set("selresultshow","all");
  }

  static void diff(GeomSequence g,String tag,String base,boolean keep,String... sub) {
    var f=Tower4tGeometry.shape(g,tag,"Difference",tag);
    f.selection("input").set(base); f.selection("input2").set(sub); f.set("keepsubtract",keep); select(f);
  }

  static void rotate(GeomSequence g,String tag,int angle,String... inputs) {
    var f=Tower4tGeometry.shape(g,tag,"Rotate",tag);
    f.selection("input").set(inputs); f.set("axistype","x"); f.set("rot",angle);
  }

  static void cone(GeomSequence g,String tag,String r,String rt,String h,String z) {
    var f=Tower4tGeometry.shape(g,tag,"Cone",tag);
    f.set("specifytop","radius"); f.set("r",r); f.set("rtop",rt);
    f.set("h",h); f.set("pos",new String[]{"0","0",z});
  }

  static void envelope(GeomSequence g,String tag,String wall,String floor) {
    CylindricalNeedlePlate.cylinder(g,tag+"Body","tower_r-("+wall+")","tower_body-("+wall+")",floor+"+("+wall+")");
    cone(g,tag+"Shoulder","tower_r-("+wall+")","tower_neck-("+wall+")","tower_shoulder",floor+"+tower_body");
    CylindricalNeedlePlate.cylinder(g,tag+"Neck","tower_neck-("+wall+")","tower_cap-("+wall+")",floor+"+tower_body+tower_shoulder");
    var f=Tower4tGeometry.shape(g,tag,"Union",tag);
    f.selection("input").set(tag+"Body",tag+"Shoulder",tag+"Neck"); f.set("intbnd",false);
  }

  static void union(ModelNode c,String tag,int d,String... s) {
    c.selection().create(tag,"Union"); c.selection(tag).set("entitydim",d); c.selection(tag).set("input",s);
  }

  static void material(ModelNode c,String tag,String sel,String sigma,String eps) {
    c.material().create(tag,"Common"); c.material(tag).selection().named(sel);
    c.material(tag).propertyGroup("def").set("electricconductivity",sigma);
    c.material(tag).propertyGroup("def").set("relpermittivity",eps);
  }

  static void potential(ModelNode c,String tag,String sel,String v) {
    c.physics("ec").create(tag,"ElectricPotential",2);
    c.physics("ec").feature(tag).selection().named(sel);
    c.physics("ec").feature(tag).set("V0",v);
  }

  static void mesh(ModelNode c,String tag,String sel,String h) {
    var mesh=c.mesh("mesh"); mesh.create(tag,"Size");
    mesh.feature(tag).selection().geom("geom1",2); mesh.feature(tag).selection().named(sel);
    mesh.feature(tag).set("custom",true); mesh.feature(tag).set("hmax",h); mesh.feature(tag).set("hmaxactive",true);
  }

  static Model build(boolean water,boolean fine,boolean lead) throws Exception {
    Model m=ModelUtil.load("FieldCase",OUT+"cylindrical_needle_plate_v1.mph");
    m.description("Nominal terminal-voltage electroquasistatic transfer only. No arc, plasma, or detector electronics.");
    for(String[] row:new String[][]{
       {"tower_r","0.86[m]"},{"tower_body","1.79[m]"},{"tower_shoulder","0.22[m]"},{"tower_neck","0.27[m]"},
       {"tower_cap","0.09[m]"},{"tower_wall","12[mm]"},{"tip_end_above_bottom","1[m]"},
       {"floor_z",water?"-total_h-tip_end_above_bottom":"-0.65[m]"}, {"air_r","6[m]"},{"air_h","5[m]"},
       {"sigma_sea","4[S/m]"},{"rx_h","0.9[m]"},{"rx_dist",water?"2[m]":"1[m]"},
       {"terminal_V","1[V]"},{"return_share","0.5"},{"test_f","1[Hz]"}})
      m.param().set(row[0],row[1]);
    var c=m.component("comp1"); var g=c.geom("geom1");
    g.feature("tip").set("rtop","0.10[mm]");
    // Keep named electrode selections across the rigid pose change.
    var deviceSelections=new ArrayList<String>();
    for(String tag:DEVICE) {
      rotate(g,"pose"+tag,water?180:90,tag); select(g.feature("pose"+tag));
      deviceSelections.add("pose"+tag);
    }
    var subtract=new ArrayList<>(deviceSelections);
    if(lead){
      var wire=CylindricalNeedlePlate.cylinder(g,"wire","2[mm]",water?"1090[mm]":"1500[mm]","0","0","10[mm]");
      if(!water){wire.set("axis",new double[]{0,1,0});wire.set("pos",new double[]{0,10,0});
        var ret=CylindricalNeedlePlate.cylinder(g,"ret","2[mm]","1500[mm]","0","10[mm]","-40[mm]");
        ret.set("axis",new double[]{0,1,0});select(ret);subtract.add("ret");}
      select(wire);subtract.add("wire");
      if(water){CylindricalNeedlePlate.cylinder(g,"cover","5[mm]","1095[mm]","5[mm]");diff(g,"jacket","cover",true,"wire");subtract.add("jacket");}
    }
    if(water) {
      envelope(g,"towerOuter","0[mm]","floor_z");
      envelope(g,"towerInner","tower_wall","floor_z");
      if(lead){diff(g,"wall0","towerOuter",true,"towerInner");diff(g,"towerWall","wall0",true,"wire","jacket");}
      else diff(g,"towerWall","towerOuter",true,"towerInner");
      CylindricalNeedlePlate.cylinder(g,"deviceWetWide","can_base_r","can_base_h-joint_h/2","0");
      CylindricalNeedlePlate.cylinder(g,"deviceWetNarrow","can_upper_r","can_upper_h-joint_h/2","can_base_h+joint_h/2");
      CylindricalNeedlePlate.cylinder(g,"deviceWetJoint","can_base_r+2[mm]","joint_h","can_base_h-joint_h/2");
      var f=Tower4tGeometry.shape(g,"deviceWetOutline","Union","Sealed envelope excluded from seawater");
      f.selection("input").set("deviceWetWide","deviceWetNarrow","deviceWetJoint"); f.set("intbnd",false);
      rotate(g,"deviceWetPose",180,"deviceWetOutline");
      if(lead){diff(g,"sw0","towerInner",false,"deviceWetPose");diff(g,"seawater","sw0",true,"wire","jacket");}
      else diff(g,"seawater","towerInner",false,"deviceWetPose");
      subtract.add("towerWall"); subtract.add("seawater");
    }
    CylindricalNeedlePlate.block(g,"ambientBox","2*air_r","2*air_r","air_h","-air_r","-air_r","floor_z");
    diff(g,"air","ambientBox",true,subtract.toArray(new String[0]));
    g.run();
    if(c.selection("geom1_air_dom").entities(3).length!=3 || (water && c.selection("geom1_seawater_dom").entities(3).length!=1))
      throw new IllegalStateException("Expected exterior air plus two sealed gas cavities and one seawater domain if applicable");
    for(String tag:DEVICE) if(c.selection("geom1_pose"+tag+"_dom").entities(3).length!=1)
      throw new IllegalStateException("Wrong transformed domain count for "+tag);
    var plastic=new ArrayList<String>();
    for(String tag:DEVICE) if(!Arrays.asList("wideCap","needle","plate").contains(tag)) plastic.add("geom1_pose"+tag+"_dom");
    if(water) plastic.add("geom1_towerWall_dom");
    if(water&&lead)plastic.add("geom1_jacket_dom");union(c,"plastic",3,plastic.toArray(new String[0]));
    var active=new ArrayList<>(Arrays.asList("geom1_air_dom","plastic"));
    if(water) active.add("geom1_seawater_dom");
    union(c,"edomain",3,active.toArray(new String[0]));
    material(c,"airMat","geom1_air_dom","0[S/m]","1");
    material(c,"plasticMat","plastic","0[S/m]","2.3");
    if(water) material(c,"salineMat","geom1_seawater_dom","sigma_sea","80");
    c.physics().create("ec","ConductiveMedia","geom1");
    c.physics("ec").selection().named("edomain");
    c.physics("ec").prop("ShapeProperty").set("order_electricpotential",2);
    potential(c,"drive","geom1_poseneedle_bnd","(1-return_share)*terminal_V");
    potential(c,"returnPort","geom1_poseplate_bnd","-return_share*terminal_V");
    c.physics("ec").create("metalCap","FloatingPotential",2);
    c.physics("ec").feature("metalCap").selection().named("geom1_posewideCap_bnd");
    if(lead){potential(c,"wireV","geom1_wire_bnd","terminal_V");if(!water)potential(c,"retV","geom1_ret_bnd","0[V]");}
    String[] far=new String[6];
    for(int i=0;i<6;i++) {
      String name="outer"+i, axis=new String[]{"x","x","y","y","z","z"}[i];
      String pos=i==4?"floor_z":i==5?"floor_z+air_h":i%2==0?"-air_r":"air_r";
      far[i]=name;
      c.selection().create(name,"Box"); c.selection(name).set("entitydim",2); c.selection(name).set("condition","inside");
      c.selection(name).set(axis+"min","("+pos+")-0.1[mm]"); c.selection(name).set(axis+"max","("+pos+")+0.1[mm]");
      int faces=c.selection(name).entities(2).length;
      if(faces==0 || (i!=4 && faces!=1)) throw new IllegalStateException(name+" contains "+faces+" faces");
    }
    union(c,"far",2,far);
    c.physics("ec").create("ground","Ground",2); c.physics("ec").feature("ground").selection().named("far");
    c.mesh().create("mesh","geom1"); var mesh=c.mesh("mesh");
    mesh.feature("size").set("custom",true); mesh.feature("size").set("hmax","1.5[m]");
    mesh.feature("size").set("hmin",fine?"0.16[mm]":"0.25[mm]");
    if(water) {
      mesh.feature("size").set("hnarrow",fine?0.14:0.09);
      mesh.feature("size").set("hgrad",fine?1.5:1.65);
    }
    mesh.create("radial","SizeExpression"); mesh.feature("radial").set("sizeexpr",
      (fine?"9[mm]+0.11":"13[mm]+0.15")+"*sqrt(x^2+(y+"+(water?"0[m]":"total_h/2")+")^2+(z+"+(water?"total_h/2":"0[m]")+")^2)");
    mesh.feature("radial").set("gridtype","cellsize"); mesh.feature("radial").set("cellsize","12[cm]");
    mesh(c,"plateLocal","geom1_poseplate_bnd",fine?"0.85[mm]":"1.25[mm]");
    mesh(c,"needleLocal","geom1_poseneedle_bnd",fine?"0.48[mm]":"0.75[mm]");
    mesh.create("tet","FreeTet"); mesh.feature("tet").selection().named("edomain"); mesh.run();
    m.study().create("std"); m.study("std").create("freq","Frequency");
    m.study("std").feature("freq").set("plist","test_f");
    return m;
  }

  static void sample(Model m,String id,String kind,double[][] p){
    var f=m.result().numerical().create("pts","Interp");
    f.set("data","dset1");f.set("expr",new String[]{"x","y","z","real(V)","real(ec.Ex)","real(ec.Ey)","real(ec.Ez)","imag(ec.Ex)","imag(ec.Ey)","imag(ec.Ez)"});
    f.setInterpolationCoordinates(p);var u=f.getData();StringBuilder b=new StringBuilder();
    for(int i=0;i<p[0].length;i++){b.append(kind+","+id);for(var v:u)b.append(","+v[0][i]);b.append("\n");}
    System.out.print(b.toString());m.result().numerical().remove("pts");
  }
  static void run(boolean water,boolean fine,boolean lead,boolean bridge)throws Exception{
    Model m=build(water,fine,lead);var c=m.component("comp1");
    m.param().set("return_share","0");
    if(bridge){c.physics("ec").feature(water?"returnPort":"drive").set("V0",water?"1[V]":"0[V]");}
    else if(water){c.physics("ec").feature("returnPort").active(false);
      c.physics("ec").create("fp","FloatingPotential",2);c.physics("ec").feature("fp").selection().named("geom1_poseplate_bnd");}
    double y=water?-2.86:-1.49,z=water?-.59:.25,s=m.param().evaluate("tip_z");
    for(int hz:fine&&lead&&!bridge?new int[]{1,10000,100000}:new int[]{1}){
      m.param().set("test_f",hz+"[Hz]");
      if(m.sol().tags().length==0)m.study("std").run();else m.sol("sol1").runAll();
      String id=(water?"W":"A")+(bridge?"S":lead?"L":"N")+(fine?"F":"B")+hz;
      var av=m.result().numerical().create("av","AvSurface");av.selection().named("geom1_poseplate_bnd");av.set("expr","real(V)");
      System.out.println("PLATE,"+id+","+av.getReal()[0][0]+","+s);m.result().numerical().remove("av");
      sample(m,id,"RX",new double[][]{{0},{y*1000},{z*1000}});
      if(hz==1&&fine){
        double[][] p=new double[3][181*101];
        for(int i=0;i<p[0].length;i++){p[1][i]=-3200+25*(i%181);p[2][i]=(water?-1480:-640)+30*(i/181);}
        sample(m,id,"MAP",p);
        if(lead){
         p=new double[3][201*101];
         for(int i=0;i<p[0].length;i++){p[water?2:1][i]=-1000*s+20-i%201;p[water?1:2][i]=-50+i/201;}
         sample(m,id,"GAS",p);
        }
      }
      if(hz==1&&lead)m.save(OUT+id+".mph");
    }
    ModelUtil.remove("FieldCase");
  }
  public static void main(String[] args)throws Exception{
    for(boolean water:new boolean[]{false,true})run(water,false,true,false);
    for(boolean water:new boolean[]{false,true})run(water,true,true,false);
    for(boolean water:new boolean[]{false,true})run(water,true,false,false);
    for(boolean water:new boolean[]{false,true})run(water,true,true,true);
  }
}