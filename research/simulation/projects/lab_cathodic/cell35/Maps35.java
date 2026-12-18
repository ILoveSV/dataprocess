import com.comsol.model.*;
import com.comsol.model.util.ModelUtil;
public class Maps35 {
public static void main(String[] args)throws Exception{
for(String id:new String[]{"gap_g010","gap_g050","gap_g200"}){
Model m=ModelUtil.load("g",Box35.path+id+".mph");
Box35.sample(m,id,"ROUND",241,161,-.24,.002,0,0,.25,.002);
ModelUtil.remove("g");}
}}