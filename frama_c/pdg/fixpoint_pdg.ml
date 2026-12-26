(* Dumps Frama-C's program dependence graph as JSON lines, one statement per line.

   For each statement of a function Eva reached, the statements it directly
   depends on:
   - data: a value it reads may come from that statement's write;
   - ctrl: whether it runs is decided by that statement (a condition, a loop,
           a jump);
   - addr: an address it uses (a pointer, an index) may come from that write;
   - prog_data: the data dependencies through the program's own memory. Frama-C's
           libc keeps hidden state (stdout, errno, the allocator), so two printf
           calls are data dependent through stdout: sound, but not a fact about the
           program. A data dependency is kept here when its statement defines part
           of what this statement reads (Inout) outside libc's variables.
   Only dependencies on source statements are kept: nodes without a statement
   (declarations, inputs, the entry) and CIL's block statements are left out.
   Two kinds of dependency the PDG misses are added, in data and prog_data:
   - a local initialised with braces (`int a[8] = {0};`) also defines its implicit
     zeros, so a read of a part of it that no write defines depends on its
     declaration;
   - strcat and strncat read their destination's string, so they depend on the
     writes of the objects it points into.
   The graph is built on Eva's results, so
   it is sound for the analysed entry point, up to Frama-C's libc
   specifications: a dependence that can occur on some execution is never
   missing, except through a libc function whose specification leaves out a
   flow (scanf's "%s" writes its whole buffer; realloc's new block does not
   come from the old one).

   Load with -load-module=eva,pdg,inout,<this>.cmxs -fixpoint-pdg <file>. Kept apart
   from fixpoint_facts so that the Phase 2 facts stay as they were built. *)

open Frama_c_kernel
open Cil_types
open Pdg_types

module Self = Plugin.Register (struct
    let name = "fixpoint-pdg"
    let shortname = "fixpoint-pdg"
    let help = "dumps the program dependence graph as JSON lines for training data"
  end)

module Output = Self.String (struct
    let option_name = "-fixpoint-pdg"
    let default = ""
    let arg_name = "file"
    let help = "write the dependencies to <file>, one JSON object per line"
  end)

let line stmt = (fst (Cil_datatype.Stmt.loc stmt)).Filepath.pos_lnum

(* The source statements behind a list of nodes, each once. A block (CIL wraps a loop body in one, on the body's
   first line) is not a source statement: what depends on it depends on the loop's test, which is listed too. *)
let stmts nodes =
  let seen = Hashtbl.create 8 in
  List.iter (fun node ->
      match PdgTypes.Node.stmt node with
      | Some { skind = Block _ | UnspecifiedSequence _; _ } | None -> ()
      | Some s -> Hashtbl.replace seen s.sid s) nodes;
  let found = Hashtbl.fold (fun _ s acc -> s :: acc) seen [] in
  List.sort (fun a b -> compare a.sid b.sid) found

let deps field found = [ field, `List (List.map (fun s -> `List [ `Int s.sid; `Int (line s) ]) found) ]

(* What a statement reads outside libc's variables. A condition's statement reads only its expression: Inout's
   inputs of an if or a switch also cover its branches, and a loop's its body (its test is an if inside). *)
let program_reads stmt =
  let read = match stmt.skind with
    | If (e, _, _, _) | Switch (e, _, _, _) | Return (Some e, _) -> Inout.expr_inputs stmt e
    | Loop _ -> Locations.Zone.bottom
    | _ -> Inout.stmt_inputs stmt
  in
  Locations.Zone.filter_base (fun base ->
      match Base.to_varinfo base with
      | vi -> not (Cil.is_in_libc vi.vattr)
      | exception Base.Not_a_C_variable -> true) read

(* The function and arguments of a call statement: a call, or a declaration initialised by one
   (`int r = f(h);`, which CIL keeps as a Local_init). *)
let call stmt =
  match stmt.skind with
  | Instr (Call (_, f, args, _)) -> Some (f, args)
  | Instr (Local_init (_, ConsInit (f, args, Plain_func), _)) -> Some (Var f, args)
  | _ -> None

(* What [stmt] may read before writing it, for the implicit zeros: [program_reads], except at a call (to a
   defined or a libc function). Inout's inputs of a call cover all the callee reads, also what it wrote first
   (`p[3] = n; g = p[3];` reads no zero of the caller's array); the callee's operational inputs do not. Its formals
   and locals are left out: a recursive call's frame has the caller's variables. *)
let zero_reads stmt =
  match call stmt with
  | Some (f, args) ->
    let zone = Eva.Results.(before stmt |> lval_deps (f, NoOffset)) in
    let zone = List.fold_left (fun z e -> Locations.Zone.join z (Inout.expr_inputs stmt e)) zone args in
    (match Eva.Results.(before stmt |> eval_callee f) with
     | Ok kfs -> List.fold_left (fun z kf ->
         let io = Inout.get_precise_inout ~stmt kf in
         Locations.Zone.join z (Locations.Zone.filter_base
                                  (Eva.Logic_inout.accept_base ~formals:false ~locals:false kf)
                                  io.Inout_type.over_inputs)) zone kfs
     | Error _ -> Locations.Zone.top)
  | None -> program_reads stmt

(* The locals of a function initialised with braces, by variable id, with their declaration. CIL keeps only the
   explicit initialisers; C sets the rest of the object to zero, and so does Eva. *)
let compound_inits fundec =
  let inits = Hashtbl.create 8 in
  List.iter (fun s ->
      match s.skind with
      | Instr (Local_init (v, AssignInit (CompoundInit _), _)) -> Hashtbl.replace inits v.vid s
      | _ -> ()) fundec.sallstmts;
  inits

(* What no write in the function defines on some path to [stmt]: the PDG answers it with an implicit input of the
   function (a node without a statement) or leaves it undefined. *)
let unwritten defining undef =
  let implicit = List.filter_map (fun (node, part) ->
      match PdgTypes.Node.elem_key node, part with
      | PdgIndex.Key.SigKey (PdgIndex.Signature.In (PdgIndex.Signature.InImpl _)), Some z -> Some z
      | PdgIndex.Key.SigKey (PdgIndex.Signature.In (PdgIndex.Signature.InImpl z)), None -> Some z
      | _ -> None) defining
  in
  List.fold_left Locations.Zone.join (Option.value undef ~default:Locations.Zone.bottom) implicit

(* The declarations whose implicit zeros [stmt] may read: the part of [unwritten] that lies in a local
   initialised with braces. A path to [stmt] in the local's scope runs its declaration (but for a goto past it),
   so on a path where no write defines that part, the zeros do. *)
let implicit_init_defs inits zone =
  if Locations.Zone.(equal zone bottom) then []
  else
    let reads vid =
      try Locations.Zone.fold_bases (fun base found ->
          found || (match Base.to_varinfo base with
              | vi -> vi.vid = vid
              | exception Base.Not_a_C_variable -> false)) zone false
      with Abstract_interp.Error_Top -> true  (* an imprecise read may read any of them *)
    in
    Hashtbl.fold (fun vid s acc -> if reads vid then s :: acc else acc) inits []

(* strcat and strncat read the string already in their destination, which the \from clauses of Frama-C's libc
   specifications leave out, so the PDG misses it. The whole objects the destination may point into stand for it. *)
let appended_to stmt =
  match call stmt with
  | Some (Var f, dest :: _) when f.vname = "strcat" || f.vname = "strncat" ->
    let pointer = Eva.Results.(before stmt |> eval_exp dest |> as_cvalue) in
    (try Cvalue.V.fold_bases (fun base zone ->
         Locations.Zone.join zone (Locations.Zone.inject base Int_Intervals.top)) pointer Locations.Zone.bottom
     with Abstract_interp.Error_Top -> Locations.Zone.top)
  | _ -> Locations.Zone.bottom

(* The data dependencies of [stmt] in all memory and in the program's own: [data], the PDG's, and the ones the
   PDG misses, the implicit zeros [stmt] reads and the destination strcat appends to.
   prog_data keeps a dependency of [data] when its statement defines part of what [stmt] reads in the program's
   own memory, so a statement defining only an address [stmt] uses stays in [addr]. *)
let program_data inits pdg stmt data =
  let find zone =
    if Locations.Zone.(equal zone bottom) then [], []
    else
      let defining, undef = Pdg.Api.find_location_nodes_at_stmt pdg stmt ~before:true zone in
      let defs = stmts (List.map fst defining) in
      defs, implicit_init_defs inits (unwritten defining undef)
  in
  let reads = program_reads stmt in
  let defs, zeros = find reads in
  let zeros = if call stmt = None then zeros else snd (find (zero_reads stmt)) in
  let appended, appended_zeros = find (appended_to stmt) in
  let missed = List.filter (fun s -> s.sid <> stmt.sid) (zeros @ appended @ appended_zeros) in
  let add found = List.sort_uniq (fun a b -> compare a.sid b.sid) (missed @ found) in
  let own = List.filter (fun s -> List.exists (fun d -> d.sid = s.sid) defs) data in
  add data, add own

let stmt_fact emit kf inits pdg stmt =
  match stmt.skind with
  | Block _ | UnspecifiedSequence _ -> ()
  | _ ->
    match Pdg.Api.find_simple_stmt_nodes pdg stmt with
    | exception Not_found -> ()  (* unreachable *)
    | [] -> ()
    | nodes ->
      let gather f = List.concat_map (f pdg) nodes in
      let self s = s.sid = stmt.sid in
      let drop_self = List.filter (fun s -> not (self s)) in
      let pos = fst (Cil_datatype.Stmt.loc stmt) in
      let data, prog_data = program_data inits pdg stmt (drop_self (stmts (gather Pdg.Api.direct_data_dpds))) in
      emit (`Assoc ([
          "tool", `String "pdg";
          "fact", `String "dependence";
          "function", `String (Kernel_function.get_name kf);
          "file", `String (Filepath.to_string_rel pos.Filepath.pos_path);
          "line", `Int pos.Filepath.pos_lnum;
          "sid", `Int stmt.sid ]
          @ deps "data" data
          @ deps "prog_data" prog_data
          @ deps "ctrl" (drop_self (stmts (gather Pdg.Api.direct_ctrl_dpds)))
          @ deps "addr" (drop_self (stmts (gather Pdg.Api.direct_addr_dpds)))))

let function_facts emit kf =
  match Kernel_function.get_definition kf with
  | exception Kernel_function.No_Definition -> ()
  | fundec ->
    if Eva.Results.is_called kf then begin
      let pdg = Pdg.Api.get kf in
      if PdgTypes.Pdg.is_top pdg || PdgTypes.Pdg.is_bottom pdg then
        emit (`Assoc [ "tool", `String "pdg"; "fact", `String "pdg_unavailable";
                       "function", `String (Kernel_function.get_name kf);
                       "top", `Bool (PdgTypes.Pdg.is_top pdg) ])
      else List.iter (stmt_fact emit kf (compound_inits fundec) pdg) fundec.sallstmts
    end

let dump file =
  let channel = open_out file in
  let count = ref 0 in
  let emit json =
    Yojson.Safe.to_channel channel json;
    output_char channel '\n';
    incr count
  in
  Globals.Functions.iter (function_facts emit);
  close_out channel;
  Self.feedback "wrote %d facts to %s" !count file

let dumped = ref false

let main () =
  let file = Output.get () in
  if file <> "" && not !dumped then begin
    if not (Eva.Analysis.is_computed ()) then Eva.Analysis.compute ();
    dump file;
    dumped := true
  end

let () = Boot.Main.extend main
