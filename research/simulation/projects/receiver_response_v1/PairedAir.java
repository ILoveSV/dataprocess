import com.comsol.model.Model;
import com.comsol.model.util.ModelUtil;

public class PairedAir {
  static final String ROOT = "C:/Users/17584/Documents/ALearning/Project/tools/DataProcess/research/";
  static final double K = 6*Math.PI*8.8541878128e-12*1e-6;

  static void solveAir(Model m,String source,String resolution,double h) throws Exception {
    var water = m.component("c");
    water.cpl().create("waterTrace","GeneralExtrusion");
    water.cpl("waterTrace").selection().named("top");
    water.cpl("waterTrace").set("usesrcmap",true);
    water.cpl("waterTrace").set("srcmap",new String[]{"x","y",""});
    water.cpl("waterTrace").set("dstmap",new String[]{"x","y",""});
    double r = m.param().evaluate("domain_radius");
    m.component().create("a",true);
    var a = m.component("a");
    a.geom().create("ga",3);
    var g = a.geom("ga");
    g.lengthUnit("m");
    g.create("air","Block");
    g.feature("air").set("size",new double[]{2*r,2*r,r});
    g.feature("air").set("pos",new double[]{-r,-r,0});
    g.run();
    a.selection().create("bottom","Box");
    a.selection("bottom").set("entitydim",2);
    a.selection("bottom").set("condition","inside");
    a.selection("bottom").set("zmin",-.001);
    a.selection("bottom").set("zmax",.001);
    if(a.selection("bottom").entities(2).length != 1) throw new IllegalStateException("Invalid air base");
    a.selection().create("farAir","Complement");
    a.selection("farAir").set("entitydim",2);
    a.selection("farAir").set("input",new String[]{"bottom"});
    a.material().create("airMat","Common");
    a.material("airMat").propertyGroup("def").set("relpermittivity","1");
    a.physics().create("esAir","Electrostatics","ga");
    a.physics("esAir").field("electricpotential").field("Va");
    a.physics("esAir").field("electricpotential").component(new String[]{"Va"});
    a.physics("esAir").prop("ShapeProperty").set("order_electricpotential",2);
    a.physics("esAir").create("mapped","ElectricPotential",2);
    a.physics("esAir").feature("mapped").selection().named("bottom");
    a.physics("esAir").feature("mapped").set("V0","c.waterTrace(withsol('sol1',c.V))");
    a.physics("esAir").create("outer","Ground",2);
    a.physics("esAir").feature("outer").selection().named("farAir");
    a.mesh().create("ma","ga");
    a.mesh("ma").feature("size").set("custom",true);
    a.mesh("ma").feature("size").set("hmax",r/6);
    a.mesh("ma").feature("size").set("hmin",h/4);
    a.mesh("ma").create("local","SizeExpression");
    a.mesh("ma").feature("local").set("sizeexpr",h+"[m]+0.14*sqrt(x^2+y^2+z^2)");
    a.mesh("ma").feature("local").set("gridtype","cellsize");
    a.mesh("ma").feature("local").set("cellsize","4[m]");
    a.mesh("ma").create("tet","FreeTet");
    a.mesh("ma").run();
    m.study().create("airStudy");
    m.study("airStudy").create("stat","Stationary");
    var stat=m.study("airStudy").feature("stat");
    stat.setSolveFor("/physics/ec",false);
    stat.setSolveFor("/physics/ge",false);
    m.study("airStudy").run();
    String airData=null;
    for(String tag:m.result().dataset().tags()) {
      var ds=m.result().dataset(tag);
      if(ds.getType().equals("Solution") && ds.getString("solution").equals("sol2")) airData=tag;
    }
    if(airData==null) throw new IllegalStateException("No air solution dataset");
    m.result().dataset().create("airRX","CutPoint3D");
    m.result().dataset("airRX").set("data",airData);
    m.result().dataset("airRX").set("pointx",new double[]{0});
    m.result().dataset("airRX").set("pointy",new double[]{20});
    m.result().numerical().create("airProbe","EvalPoint");
    m.result().numerical("airProbe").set("data","airRX");
    m.result().dataset("airRX").set("pointz",new double[]{0});
    m.result().numerical("airProbe").set("expr",new String[]{"a.Va","c.waterTrace(withsol('sol1',c.V))"});
    double[][] trace=m.result().numerical("airProbe").getReal();
    System.out.printf(java.util.Locale.ROOT,"ICCP_TRACE,%s,%s,%.12g,%.12g%n",source,resolution,trace[0][0],trace[1][0]);
    m.result().numerical("airProbe").set("expr",new String[]{"-a.Vax","-a.Vay","-a.Vaz"});
    for(double z:new double[]{.5,1,2,4,8,12}) {
      m.result().dataset("airRX").set("pointz",new double[]{z});
      double[][] e=m.result().numerical("airProbe").getReal();
      if(e.length!=3 || e[0].length!=1 || !Double.isFinite(Math.hypot(Math.hypot(e[0][0],e[1][0]),e[2][0]))) {
        throw new IllegalStateException("Invalid air sample");
      }
      System.out.printf(java.util.Locale.ROOT,"ICCP_RX,%s,%s,%.9g,%.12g,%.12g,%.12g%n",
          source,resolution,z,K*e[0][0],K*e[1][0],K*e[2][0]);
    }
    System.out.println("AIRGRID,"+source+","+java.util.Arrays.deepHashCode(a.mesh("ma").getVertex())+","+java.util.Arrays.deepHashCode(a.mesh("ma").getElem("tet")));
    var n=m.result().numerical().create("lineSample","Interp");
    n.set("data",airData);
    n.set("expr",new String[]{"a.Va","-a.Vax","-a.Vay","-a.Vaz"});
    double[][] p=new double[3][101];
    for(int i=0;i<101;i++){p[0][i]=-120+2*i;p[1][i]=20;p[2][i]=1;}
    n.setInterpolationCoordinates(p);double[][][] u=n.getData();
    for(int i=0;i<101;i++)System.out.println("LINE,"+source.substring(7)+","+p[0][i]+","+u[0][0][i]+","+u[1][0][i]+","+u[2][0][i]+","+u[3][0][i]);
    m.save(ROOT+"simulation/projects/receiver_response_v1/iccp_air_"+source+"_"+resolution+".mph");
    ModelUtil.remove("IccpInput");
  }
}
