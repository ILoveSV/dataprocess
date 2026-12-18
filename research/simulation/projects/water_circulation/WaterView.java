import com.comsol.model.*;
import com.comsol.model.util.ModelUtil;
public class WaterView {
 public static void main(String[] args)throws Exception{
 Model model=ModelUtil.load("G",Pump180.root+"models/water_system_3d_minimal_electric_v13.mph");
 model.param().set("water_volume","180[L]");var c=model.component("comp1");c.geom("geom1").feature("water").label("180 L water");var g=c.geom("geom1");
 for(String t:g.feature().tags()){
 if(t.equals("fin")||t.startsWith("obs")||t.startsWith("tank")&&!t.equals("tankShell"))continue;
 int k=t.contains("Glass")?6:t.contains("Frame")?8:t.equals("floor")?9:t.equals("water")?1:t.contains("Cable")?2:t.startsWith("pump")||t.startsWith("motor")?4:t.equals("tankShell")?3:5;
 g.feature(t).set("selresult",true);double[][] rgb={{0,0,0},{.13,.62,.90},{.12,.12,.12},{1,1,1},{.02,.32,.85},{.45,.5,.55},{.78,.89,.94},{0,0,0},{.035,.04,.05},{.91,.91,.90}};g.feature(t).set("color","custom");g.feature(t).set("customcolor",rgb[k]);
 }
 g.run();c.view("view1").set("showgrid",false);
 var cam=c.view("view1").camera();cam.set("projection","orthographic");cam.set("position",new double[]{7,9,7});cam.set("target",new double[]{.4,-1.6,.75});cam.set("up",new double[]{0,0,1});cam.set("orthoscale",10.3);
 int width=1800,height=1140; String filename=Pump180.out+"water180.png";
    ModelEntityImage image = model.component("comp1").geom("geom1").image();
    image.set("view", "view1");
    image.set("zoomextents", false);
    image.set("showselection", true);
    image.set("showmaterial", false);
    image.set("drawmode", "off");
    image.set("showgrid", false);
    image.set("grid", false);
    image.set("background", "color");
    image.set("customcolor", new double[] {1, 1, 1});
    image.set("size", "manualweb");
    image.set("widthpx", Integer.toString(width));
    image.set("heightpx", Integer.toString(height));
    image.set("pngfilename", filename);
    image.export();
  }
}
