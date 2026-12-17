import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;
import com.comsol.model.ModelNode;
public class ChapterThree {
  static void potential(ModelNode c, String phy, String tag, String sel, String value) {
    c.physics(phy).create(tag,"ElectricPotential",2);
    c.physics(phy).feature(tag).selection().named(sel);
    c.physics(phy).feature(tag).set("V0",value);
  }

  static void union(ModelNode c,String tag,int dim,String... input) {
    c.selection().create(tag,"Union");
    c.selection(tag).set("entitydim",dim);
    c.selection(tag).set("input",input);
  }

  static void exterior(ModelNode c,String tag,String domains) {
    c.selection().create(tag,"Adjacent");
    c.selection(tag).set("entitydim",3);
    c.selection(tag).set("outputdim",2);
    c.selection(tag).set("input",new String[]{domains});
    c.selection(tag).set("exterior",true);
    c.selection(tag).set("interior",false);
  }

  static void far(ModelNode c,String tag,String source) {
    c.selection().create(tag,"Difference");
    c.selection(tag).set("entitydim",2);
    c.selection(tag).set("add",new String[]{source});
    c.selection(tag).set("subtract",new String[]{"seaSurface"});
  }

  static void material(ModelNode c,String tag,String sel,String sigma,String er) {
    c.material().create(tag,"Common");
    c.material(tag).selection().named(sel);
    c.material(tag).propertyGroup("def").set("electricconductivity",sigma);
    c.material(tag).propertyGroup("def").set("relpermittivity",er);
  }

  static Model build(double r,double h,double growth,double k) {
    Model m=ModelUtil.create("Layers");
    m.label("Finite water layer and conducting sediment: balanced current benchmark");
    m.param().set("sigmaWater","4[S/m]");
    m.param().set("reflection",Double.toString(k));
    m.param().set("sigmaSediment","sigmaWater*(1-reflection)/(1+reflection)");
    m.param().set("sampleCurrent","50[A]");
    m.param().set("sourceRadius","2[m]");
    m.component().create("c",true);
    var c=m.component("c");
    c.geom().create("g",3);
    var g=c.geom("g");
    g.lengthUnit("m");
    for(String tag:new String[]{"water","sediment","air"}) {
      boolean water=tag.equals("water"), air=tag.equals("air");
      g.create(tag,"Block");
      g.feature(tag).set("size",new double[]{2*r,2*r,water?100:air?r:r-100});
      g.feature(tag).set("pos",new double[]{-r,-r,water?-100:air?0:-r});
      g.feature(tag).set("selresult",true);
    }
    for(int sign:new int[]{1,-1}) {
      String tag=sign>0?"source":"sink";
      g.create(tag,"Sphere");
      g.feature(tag).set("r","sourceRadius");
      g.feature(tag).set("pos",new double[]{25*sign,0,-50});
      g.feature(tag).set("selresult",true);
    }
    g.run();
    c.selection().create("seaSurface","Box");
    c.selection("seaSurface").set("entitydim",2);
    c.selection("seaSurface").set("condition","inside");
    c.selection("seaSurface").set("zmin",-.001);
    c.selection("seaSurface").set("zmax",.001);
    if(c.selection("seaSurface").entities(2).length!=1) throw new IllegalStateException("Sea surface selection");
    union(c,"ocean",3,"g_water_dom","g_source_dom","g_sink_dom");
    union(c,"conductors",3,"ocean","g_sediment_dom");
    exterior(c,"conductingExterior","conductors");
    exterior(c,"airExterior","g_air_dom");
    far(c,"wetFar","conductingExterior");
    far(c,"airFar","airExterior");
    material(c,"oceanMat","ocean","sigmaWater","80");
    material(c,"sedimentMat","g_sediment_dom","sigmaSediment","20");
    material(c,"airMat","g_air_dom","0[S/m]","1");
    c.physics().create("ec","ConductiveMedia","g");
    c.physics("ec").selection().named("conductors");
    c.physics("ec").prop("ShapeProperty").set("order_electricpotential",2);
    for(String tag:new String[]{"source","sink"}) {
      c.cpl().create(tag+"Int","Integration");
      c.cpl(tag+"Int").selection().named("g_"+tag+"_dom");
      c.physics("ec").create(tag,"CurrentSource",3);
      c.physics("ec").feature(tag).selection().named("g_"+tag+"_dom");
      c.physics("ec").feature(tag).set("Qj",(tag.equals("sink")?"-":"")+"sampleCurrent/"+tag+"Int(1)");
    }
    c.physics("ec").create("outer","Ground",2);
    c.physics("ec").feature("outer").selection().named("wetFar");
    c.physics().create("es","Electrostatics","g");
    c.physics("es").selection().named("g_air_dom");
    c.physics("es").prop("ShapeProperty").set("order_electricpotential",2);
    c.physics("es").field("electricpotential").field("Va");
    c.physics("es").field("electricpotential").component(new String[]{"Va"});
    potential(c,"es","sea","seaSurface","V");
    c.physics("es").create("outer","Ground",2);
    c.physics("es").feature("outer").selection().named("airFar");
    c.mesh().create("mesh","g");
    c.mesh("mesh").feature("size").set("custom",true);
    c.mesh("mesh").feature("size").set("hmax",r/5);
    c.mesh("mesh").feature("size").set("hmin",.35);
    c.mesh("mesh").create("refine","SizeExpression");
    c.mesh("mesh").feature("refine").set("sizeexpr",h+"[m]+"+growth+"*min(sqrt((x-25[m])^2+y^2+(z+50[m])^2),sqrt((x+25[m])^2+y^2+(z+50[m])^2))");
    c.mesh("mesh").feature("refine").set("gridtype","cellsize");
    c.mesh("mesh").feature("refine").set("cellsize","5[m]");
    c.mesh("mesh").create("tet","FreeTet");
    c.mesh("mesh").run();
    m.study().create("std");
    m.study("std").create("stat","Stationary");
    m.study("std").createAutoSequences("all");
    var solver=m.sol("sol1").feature("s1");
    solver.create("fc1","FullyCoupled");
    for(String tag:solver.feature().tags()) {
      if(solver.feature(tag).getType().equals("Segregated")) solver.feature().remove(tag);
    }
    return m;
  }


  static Model sphere(){
    Model m=ModelUtil.create("S");
    m.param().set("a","1[mm]"); m.param().set("R","10[mm]");
    m.param().set("E0","1[V/m]"); m.param().set("hs","0.35[mm]");
    m.component().create("c",true);
    var c=m.component("c"); var g=c.geom().create("g",3);
    g.lengthUnit("m");
    for(String[] s:new String[][]{{"outer","R"},{"inner","a"}}) {
      g.create(s[0],"Sphere");g.feature(s[0]).set("r",s[1]);
      g.feature(s[0]).set("selresult",true);
      g.feature(s[0]).set("selresultshow","all");
    }
    g.create("shell","Difference");g.feature("shell").selection("input").set("outer");
    g.feature("shell").selection("input2").set("inner");g.feature("shell").set("keepsubtract",true);
    g.feature("shell").set("selresult",true);
    g.feature("shell").set("selresultshow","all");g.run();
    c.material().create("airMat","Common");c.material("airMat").selection().named("g_shell_dom");
    c.material("airMat").propertyGroup("def").set("relpermittivity","1");
    c.physics().create("es","Electrostatics","g");
    c.physics("es").selection().named("g_shell_dom");
    c.physics("es").create("sphereZero","Ground",2);
    c.physics("es").feature("sphereZero").selection().named("g_inner_bnd");
    c.selection().create("outerSelect","Difference");c.selection("outerSelect").set("entitydim",2);
    c.selection("outerSelect").set("add",new String[]{"g_shell_bnd"});
    c.selection("outerSelect").set("subtract",new String[]{"g_inner_bnd"});
    c.physics("es").create("excitation","ElectricPotential",2);
    c.physics("es").feature("excitation").selection().named("outerSelect");
    c.physics("es").feature("excitation").set("V0","-E0*z*(1-(a/R)^3)");
    c.cpl().create("sphereInt","Integration");
    c.cpl("sphereInt").selection().named("g_inner_bnd");c.cpl("sphereInt").set("intorder",8);
    c.variable().create("diag");
    c.variable("diag").set("charge","epsilon0_const*(es.Ex*x+es.Ey*y+es.Ez*z)/a");
    c.mesh().create("mesh","g");
    c.mesh("mesh").feature("size").set("custom",true);
    c.mesh("mesh").feature("size").set("hmax","2[mm]");
    c.mesh("mesh").feature("size").set("hmin","0.06[mm]");
    c.mesh("mesh").create("sphereSize","Size");
    c.mesh("mesh").feature("sphereSize").selection().geom("g",2);
    c.mesh("mesh").feature("sphereSize").selection().named("g_inner_bnd");
    c.mesh("mesh").feature("sphereSize").set("custom",true);
    c.mesh("mesh").feature("sphereSize").set("hmaxactive",true);
    c.mesh("mesh").feature("sphereSize").set("hmax","hs");
    c.mesh("mesh").create("tet","FreeTet");
    c.mesh("mesh").feature("tet").selection().named("g_shell_dom");
    m.study().create("std");m.study("std").create("stat","Stationary");
    m.result().numerical().create("audit","EvalGlobal");
    m.result().numerical("audit").set("expr",new String[]{
        "sphereInt(if(z>0,charge,-charge))","sphereInt(charge)","6*pi*epsilon0_const*a^2*E0"});
    return m;
  }

 static void sample(Model m,String name,double[][] xyz,String... expr)throws Exception{
   var n=m.result().numerical().create("pts","Interp");
   n.set("data","dset1"); n.set("expr",expr);n.setInterpolationCoordinates(xyz);
   double[][][] u=n.getData();
   {var w=System.out;
    for(int k=0;k<xyz[0].length;k++){
     w.print(name+",");for(double[] v:xyz) w.print(v[k]+",");
     for(int j=0;j<expr.length;j++) w.print(u[j][0][k]+(j+1==expr.length?"":","));
     w.println();
    }
   }
   m.result().numerical().remove("pts");
 }
 public static void main(String[] args)throws Exception{
  Model s=sphere();
  for(String h:new String[]{"0.35","0.18","0.10"}){
   s.param().set("hs",h+"[mm]");s.component("c").mesh("mesh").run();s.study("std").run();
   double[][] q=s.result().numerical("audit").getReal();
   System.out.println("CHECK,"+h+","+q[0][0]+","+q[1][0]+","+q[2][0]);
  }
  var mesh=s.component("c").mesh("mesh");
  double[][] v=mesh.getVertex();int[][] f=mesh.getElem("tri");
  {var w=System.out;
   for(int i=0;i<f[0].length;i++){
    w.print("tri,");for(int j=0;j<9;j++)w.print(v[j%3][f[j/3][i]]+(j==8?"":","));
    w.println();
   }
  }
  double[][] sp=new double[3][181];
  for(int i=0;i<=180;i++){sp[0][i]= .001002*Math.sin(Math.toRadians(i));sp[2][i]= .001002*Math.cos(Math.toRadians(i));}
  sample(s,"sphere",sp,"charge*a/0.001002[m]");
  ModelUtil.remove("S");
  Model m=build(700,1.3,.065,.5);m.sol("sol1").runAll();
  double[][] line=new double[3][41];
  for(int i=0;i<=40;i++){line[0][i]=5*i;line[1][i]=.137;line[2][i]=1;}
  sample(m,"air_line",line,"Va","es.Ex","es.Ey","es.Ez");
  for(int side=0;side<2;side++){
   int nz=side==0?121:60;
   double[][] p=new double[3][181*nz];
   for(int i=0;i<p[0].length;i++){p[0][i]=i%181*2-180;p[1][i]=.137;p[2][i]=i/181+(side==0?-120.01:.01);}
   sample(m,side==0?"wet":"dry",p,side==0?"V":"Va");
  }
  ModelUtil.remove("Layers");
 }
}
